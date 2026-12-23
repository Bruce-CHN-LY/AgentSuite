"""Search a verified Markdown snapshot using a disposable local embedding runner."""
import argparse
from contextlib import contextmanager
import fcntl
from http.client import HTTPConnection, HTTPException
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time

from memory import scoped as selected, DEFAULT_ROOT, Memory, atomic, decode_markdown, encode, sha

RUNTIME = Path('@BASE@/embedding')
OLLAMA = '@OLLAMA@'
MODEL = 'qwen3-embedding:0.6b'
MODEL_DIGEST = 'ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d'
MODEL_MANIFEST = RUNTIME / 'models/manifests/registry.ollama.ai/library/qwen3-embedding/0.6b'
DIMENSIONS = 512
CHUNK_SIZE = 400
MAX_CHUNKS = 2000
HISTORY_PREFIXES = ('对话归档/', '交接记录/')
PARAGRAPH = re.compile(r'\S.*?(?=\n[ \t]*\n|\Z)', re.DOTALL)


def request(port, path, body=None, timeout=90):
    # HTTPConnection uses a literal loopback address, with no proxy or redirects.
    connection = HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        connection.request('GET' if body is None else 'POST', path, body=None if body is None else encode(body),
                           headers={'Content-Type': 'application/json'})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f'LOCAL_EMBEDDING_HTTP_{response.status}')
        return json.loads(response.read(4 * 1024 * 1024))
    finally:
        connection.close()


@contextmanager
def runner():
    if not Path('@BASE@/app/semantic.on').exists() or not MODEL_MANIFEST.is_file():
        raise ValueError('LOCAL_MODEL_MISSING')
    if sha(MODEL_MANIFEST.read_bytes()) != MODEL_DIGEST:
        raise ValueError('LOCAL_MODEL_MISSING_OR_CHANGED')
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='runner-', dir=RUNTIME/'work') as work:
        env = {'HOME': work, 'TMPDIR': work, 'PATH': '/usr/bin:/bin',
               'OLLAMA_MODELS': str(RUNTIME/'models'), 'OLLAMA_HOST': f'127.0.0.1:{port}',
               'OLLAMA_NO_CLOUD': '1', 'OLLAMA_NOPRUNE': '1', 'OLLAMA_NUM_PARALLEL': '1',
               'OLLAMA_CONTEXT_LENGTH': '4096', 'OLLAMA_KV_CACHE_TYPE': 'f16'}
        with (Path(work)/'runner.log').open('wb') as log:
            process = subprocess.Popen([OLLAMA, 'serve'], env=env, stdout=log, stderr=log,
                                       start_new_session=True)
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise ValueError('LOCAL_EMBEDDING_RUNNER_EXITED')
                    try:
                        models = request(port, '/api/tags', timeout=2)['models']
                    except (ConnectionRefusedError, TimeoutError):
                        time.sleep(0.1)
                        continue
                    break
                else:
                    raise ValueError('LOCAL_EMBEDDING_START_TIMEOUT')
                if [(m['name'], m['digest']) for m in models] != [(MODEL, MODEL_DIGEST)]:
                    raise ValueError('LOCAL_MODEL_IDENTITY_MISMATCH')
                yield port
            finally:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=4)
                except ProcessLookupError:
                    process.wait()
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def vector_ok(vector):
    return (isinstance(vector, list) and len(vector) == DIMENSIONS
            and all(type(x) in (float, int) and math.isfinite(x) and abs(x) <= 1.001 for x in vector)
            and 0.98 <= sum(x*x for x in vector) <= 1.02)


def embeddings(port, texts):
    result = request(port, '/api/embed', {'model': MODEL, 'input': texts, 'dimensions': DIMENSIONS,
                                         'truncate': False, 'options': {'num_ctx': 4096}})
    vectors = result['embeddings']
    if result.get('model') != MODEL or len(vectors) != len(texts) or not all(map(vector_ok, vectors)):
        raise ValueError('INVALID_EMBEDDING_RESPONSE')
    return vectors


def snapshot(memory, history, project):
    with memory.locked(write=False):
        files = selected(memory.gate()['files'],project,history)
        rows = []
        for name, digest in files.items():
            raw = memory.path(name).read_bytes()
            if sha(raw) != digest:
                raise ValueError('SOURCE_CHANGED_DURING_SEARCH')
            source = decode_markdown(raw)
            last_start, line = 0, 1
            for paragraph in PARAGRAPH.finditer(source):
                start, end = paragraph.span()
                while start < end:
                    line += source.count('\n', last_start, start)
                    last_start = start
                    window = source[start:min(start + CHUNK_SIZE, end)]
                    text = window.strip()
                    # A path provides context and keeps cache keys tied to their file.
                    embedding_text = f'{name}\n{text}'
                    rows.append({'path': name, 'sha256': digest, 'line': line, 'start': start,
                                 'length': len(window), 'text': text, 'input': embedding_text,
                                 'key': sha(embedding_text.encode()),
                                 'historical_evidence': name.startswith(HISTORY_PREFIXES)})
                    if len(rows) > MAX_CHUNKS:
                        raise ValueError('VECTOR_SCOPE_TOO_LARGE')
                    start += len(window) - (60 if start + len(window) < end else 0)
        return files, rows


def load_cache(path):
    if not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        return {}
    try:
        cached = json.loads(path.read_bytes())
        if cached['format'] == [1, MODEL_DIGEST, DIMENSIONS, CHUNK_SIZE]:
            return {key: value for key, value in cached['vectors'].items() if vector_ok(value)}
    except (ValueError, KeyError, TypeError, OverflowError, AttributeError):
        pass
    return {}


def search(memory, query, limit, history, project):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}',project):
        raise ValueError('INVALID_PROJECT')
    memory.path('.governance/vector').mkdir(mode=0o700, exist_ok=True)
    cache_path = memory.path(f'.governance/vector/{project}-{"with-history" if history else "project"}.json')
    lock_path = memory.path('.governance/vector/lock')
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        files, rows = snapshot(memory,history,project)
        cached = load_cache(cache_path)
        inputs = {row['key']: row['input'] for row in rows}
        vectors = {key: cached[key] for key in inputs if key in cached}
        missing = [(key, text) for key, text in inputs.items() if key not in vectors]
        instruction = 'Instruct: Given a question, retrieve relevant project memory passages.\nQuery: '
        try:
            with runner() as port:
                query_vector, = embeddings(port, [instruction + query])
                for start in range(0, len(missing), 16):
                    batch = missing[start:start + 16]
                    for (key, _), vector in zip(batch, embeddings(port, [text for _, text in batch])):
                        vectors[key] = vector
        except (OSError,HTTPException,ValueError,KeyError,TypeError,subprocess.SubprocessError) as error:
            if 'IDENTITY' in str(error) or 'CHANGED' in str(error) or 'SYMLINK' in str(error):
                raise
            with memory.locked(write=False):
                if selected(memory.gate()['files'],project,history)!=files:
                    raise ValueError('SOURCE_CHANGED_DURING_SEARCH_RETRY')
                result=memory.search(query,limit,project,history)
                if selected(memory.gate()['files'],project,history)!=files:
                    raise ValueError('SOURCE_CHANGED_DURING_SEARCH_RETRY')
                return dict(result,fallback='VECTOR_UNAVAILABLE:'+type(error).__name__)
        with memory.locked(write=False):
            check = memory.gate()
            if selected(check['files'],project,history) != files:
                raise ValueError('SOURCE_CHANGED_DURING_SEARCH_RETRY')
            if vectors != cached or not cache_path.exists():
                atomic(cache_path, encode({'format': [1, MODEL_DIGEST, DIMENSIONS, CHUNK_SIZE], 'vectors': vectors}))

    for row in rows:
        row.pop('input')
        row['score'] = round(sum(a*b for a, b in zip(query_vector, vectors[row.pop('key')])), 5)
    rows.sort(key=lambda row: (-row['score'], row['path'], row['start']))
    return {'result': 'MATCHES' if rows else 'NO_MATCHES', 'mode': 'local-vector',
            'model': MODEL, 'model_sha256': MODEL_DIGEST, 'project':project,
            'history_included': history, 'checked_at': check['checked_at'],
            'indexed_chunks': len(inputs), 'embedded_chunks': len(missing), 'results': rows[:limit],
            'note': '按文本相似度排序。评分不代表事实可信度或当前授权。按 path 和 start 回读来源。'}


"""Supplement CLI results with bounded, versioned excerpts from vetted Markdown."""
import math,os,re,stat
from pathlib import Path
from hashlib import sha256

# Local deployment populates this from reviewed pins, never from query text.
REPORT_PINS = {}

def _terms(s):
    out=set()
    for w in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',s.lower()):
        if w.isascii():
            if len(w)>1:out.add(w)
        else:out.update(w[i:i+2] for i in range(len(w)-1))
    return out-{'什么','哪些','是否','能否','怎么','怎样','可以','需要','不能','一个','我们','这个','多少','根据','如何','已经','知道','还有','分别','项目','阶段','几个','请给','给出','同一','当时','记录','材料'}

def _safe_read(path,digest):
    p=Path(path)
    if not p.is_absolute() or p.resolve()!=p or p.suffix!='.md':
        raise ValueError('REPORT_PATH_INVALID')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size>1048576:
            raise ValueError('REPORT_TYPE_OR_SIZE')
        raw=f.read(1048577)
        if len(raw)>1048576 or sha256(raw).hexdigest()!=digest:
            raise ValueError('REPORT_VERSION_CHANGED:'+p.name)
        return raw.decode('utf-8')

def _reports(project,index):
    result={}
    for path,digest in REPORT_PINS.get(project,{}).items():
        name=Path(path).name
        rows=[line.split('|') for line in index.splitlines() if line.startswith('|')]
        matches=[r[1].strip() for r in rows if len(r)>3 and r[2].strip()==name]
        if len(matches)!=1 or name in result:raise ValueError('REPORT_INDEX_MISMATCH:'+name)
        result[name]=(matches[0],digest,_safe_read(path,digest))
    return result

def _blocks(name,topic,digest,source):
    # Preserve heading ancestry, original line coordinates and whole paragraphs.
    heads=[]; group=[]; fence=None; parts=[]
    def finish():
        if group:parts.append((list(heads),group.copy()));group.clear()
    for ln,line in enumerate(source.splitlines(),1):
        if fence:
            if line.strip().startswith(fence):fence=None
            continue
        if line.strip().startswith(('```','~~~')):
            finish();fence=line.strip()[:3];continue
        match=re.match(r'^(#{1,6})\s+(.+)',line)
        if match:
            finish();level=len(match[1])
            heads[:]=[h for h in heads if h[0]<level]
            heads.append((level,match[2].strip()))
        elif line.strip():
            if line.startswith(('- ','* ')) or re.match(r'^\[.*?\]\(',line):finish()
            group.append((ln,line.strip()))
            if line.startswith(('- ','* ')):finish()
    finish()
    if fence:raise ValueError('UNTERMINATED_CODE_BLOCK:'+name)
    for heading,rows in parts:
        section=' / '.join(h[1] for h in heading if h[0]>1) or (heading[-1][1] if heading else name)
        # Table rows stand alone. Adjacent explanatory text remains one unit.
        # Keep the table defining a measurement with its interpretation.
        numeric=any(re.search(r'\d+/\d+',line) and line.startswith('|') for _,line in rows)
        if numeric and sum(len(line) for _,line in rows)<720:
            yield dict(path=name,topic=topic,section=section,sha256=digest,start=rows[0][0],
                       end=rows[-1][0],lines=rows,table=False,body='\n'.join(x[1] for x in rows))
            continue
        for i,(ln,line) in enumerate(rows):
            table=line.startswith('|')
            if table and (re.fullmatch(r'[- |:]+',line) or (i+1<len(rows) and re.fullmatch(r'[- |:]+',rows[i+1][1]))):continue
            if not table and i and not rows[i-1][1].startswith('|'):continue
            batch=[(ln,line)]
            if not table:
                for more in rows[i+1:]:
                    if more[1].startswith('|'):break
                    batch.append(more)
            yield dict(path=name,topic=topic,section=section,sha256=digest,start=ln,end=batch[-1][0],
                       lines=batch,table=table,body='\n'.join(x[1] for x in batch))

def _rank(reports,query):
    blocks=[b for name,args in reports.items() for b in _blocks(name,*args)]
    q=_terms(query)
    if not q:return []
    # Distinguish metric definitions and evaluation protocols from general mentions.
    quantitative=bool(re.search('百分点|降幅|通过率|命中率|准确率|幻觉率|提升率|评测|成绩',query))
    metrics={'测试','评测','规则','样本','评分','对照','实测','判断','虚构','离线'}
    for b in blocks:b['terms']=_terms(b['body'])
    weights={t:1+math.log((1+len(blocks))/(1+sum(t in b['terms'] for b in blocks))) for t in q}
    for b in blocks:
        overlap=q & b.pop('terms')
        score=sum(weights[t] for t in sorted(overlap))
        score+=sum(weights[t]*0.6 for t in sorted(_terms(b['section']) & q))
        if quantitative:
            cues=metrics & _terms(b['body']+b['section'])
            score+=1.7*len(cues)
            if len(cues)>=2 and re.search(r'\d+\s*(?:/\d+|%|题|次|个样本)',b['body']):score+=6
        # A complete phrase remains eligible even in a long, single-section report.
        phrase=query.strip().casefold()
        if len(phrase)>=2 and phrase in b['body'].casefold():score+=5
        if b['table']:score*=0.8
        b['eligible']=score>=3.1
        b['score']=round(score/(1+len(b['body'])/1600),4)
        b['matched']=sorted(overlap)
    return sorted([b for b in blocks if b['eligible']],key=lambda b:(-b['score'],b['path'],b['start']))

def _evidence(project,cards,reports,query,limit=1800):
    if not 100<=limit<=1800:raise ValueError('EVIDENCE_LIMIT')
    picked=[];missing=[];ranked=_rank(reports,query)
    def add(b):
        label=b.get('topic','')+' '+b['path']+' '+b['section']+' L'+str(b['start'])+'–'+str(b['end'])+' #'+b['sha256'][:12]
        value=b['body']
        if any(value==item['body'] for item in picked):return
        size=len(label)+len(value)+10
        if sum(x['size'] for x in picked)+size>limit:
            missing.append(dict(path=b['path'],start=b['start'],end=b['end'],reason='budget',sha256=b['sha256']))
            return
        picked.append(dict(b,label=label,size=size))
    for b in ranked[:2]:add(b)
    for c in cards:
        if not c['path'].startswith('项目/'+project+'/'):raise ValueError('CARD_SCOPE')
        first=c['text'].split('\n\n')[0].strip()
        if first and _terms(query)&_terms(first):
            add(dict(path=c['path'],section='摘要',start=1,end=first.count('\n')+1,sha256=c['sha256'],body=first))
        if c.get('next_offset') is not None:
            missing.append(dict(path=c['path'],reason='brief_incomplete',offset=c['next_offset']))
    mapping={};parts=[]
    for i,b in enumerate(picked,1):
        k='M%02d'%i
        parts.append('['+k+'] '+b['label'].strip()+'\n'+b['body'])
        mapping[k]={a:v for a,v in b.items() if a not in ('size','lines','body','label','table')}
    material='\n'.join(parts)
    if len(material)>limit:raise ValueError('EVIDENCE_OVERFLOW')
    return dict(memory=material,mapping=mapping,omitted=missing,
                follow=[(b['path'],b['start'],b['end'],b['score']) for b in ranked[:2]],
                status='partial' if missing else ('excerpts' if picked else 'no_match'),
                note='仅为项目索引摘录，未证明语义完整。缺段、截断或版本不符时核对原文，勿推断授权。')

def evidence_search(memory,query,limit,history,project):
    if history or project in ('personal','shared-experience') or project.endswith('-personal'):
        return search(memory,query,limit,history,project)
    def sources():
        with memory.locked(write=False):
            files=selected(memory.gate()['files'],project,False)
            names=[f'项目/{project}/{title}.md' for title in ('状态','任务','决策','风险')]
            cards=[memory.read(name,limit=1048576,checked_files=files) for name in names if name in files]
            if any(files.get(c['path'])!=c['sha256'] for c in cards):raise ValueError('CARD_VERSION_CHANGED')
            reports=_reports(project,cards[0]['text'])
            # Indexed local topics must also be present in the approved project snapshot.
            for line in cards[0]['text'].splitlines():
                cells=line.split('|')
                if len(cells)<4 or not line.startswith('|'):continue
                key=cells[2].strip()
                if key in files and key not in names and key.endswith('.md'):
                    if key in reports:raise ValueError('DUPLICATE_INDEX_REFERENCE')
                    if len(reports)>=64:raise ValueError('EVIDENCE_SCOPE_TOO_LARGE')
                    doc=memory.read(key,limit=1048576,checked_files=files)
                    reports[key]=(cells[1].strip(),files[key],doc['text'])
            return files,cards,reports
    before=sources()
    result=search(memory,query,limit,False,project)
    reports=dict(before[2])
    # A vector or keyword hit outside the directory can supply its containing section.
    for hit in result['results']:
        key=hit['path']
        if before[0].get(key)!=hit['sha256']:raise ValueError('HIT_OUTSIDE_SNAPSHOT')
        if key not in reports and key not in {c['path'] for c in before[1]} and key.endswith('.md'):
            doc=memory.read(key,limit=1048576,checked_files=before[0])
            reports[key]=('命中文档',hit['sha256'],doc['text'])
    extra=_evidence(project,before[1],reports,query)
    if sources()!=before:raise ValueError('SOURCE_CHANGED_DURING_EVIDENCE')
    return dict(result,evidence=extra)


def stop_on_term(_signum, _frame):
    raise KeyboardInterrupt


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop_on_term)
    parser = argparse.ArgumentParser(prog='agent-memory semantic', description=__doc__)
    parser.add_argument('query')
    parser.add_argument('--project', required=True)
    parser.add_argument('--history', action='store_true', help='only project-specific archive folders')
    parser.add_argument('--limit', type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    try:
        query = args.query.strip()
        if not 1 <= len(query) <= 500:
            raise ValueError('QUERY_LENGTH_MUST_BE_1_TO_500')
        result = evidence_search(Memory(DEFAULT_ROOT), query, args.limit,args.history,args.project)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, HTTPException) as error:
        print(json.dumps({'result': 'SEMANTIC_BLOCKED', 'error': str(error),
                          'hint': '先检查项目与来源版本，校验失败时停止使用该结果。'}, ensure_ascii=False))
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
