"""Local's scoped, local experience cards. Writes use the installed agent-memory CLI."""
import argparse
from collections import Counter
import fcntl
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

from memory import DEFAULT_ROOT, Memory, atomic, encode, sha, now
import semantic as sem

CLI = ['@BASE@/app/bin/agent-memory']
PREFIX = '项目/shared-experience/经验/'
LABELS = dict(title='标题', domain='领域', tags='关键词', problem='问题', cause='原因',
              method='可复用做法', applies='适用条件', excludes='不适用条件', verify='验证方法')
STATES = ('待验证', '已验证', '待复核', '已失效')
ID = r'EXP-[a-f0-9]{16}'
SECRET = re.compile(r'(?i)https?://|www\.|[\w.+-]+@[\w.-]+\.[a-z]+|(?:\d{1,3}\.){3}\d{1,3}|'
                    r'/(?:users|home|private|var|etc|root)/|[a-z]:\\|-----BEGIN|'
                    r'sk-[a-z0-9_-]{10,}|gh[pousr]_[a-z0-9_]{10,}|AKIA[A-Z0-9]{16}|'
                    r'\bBearer\s+\S+|(?:password|token|api[_ -]?key|密码|密钥|口令)\s*[:=：]|'
                    r'\b1[3-9]\d{9}\b|\[\[|!\[|\]\(|<[^>]*>|\x60')
def require(ok, code):
    if not ok:
        raise ValueError(code)

def clean(s, n=240):
    require(isinstance(s, str) and 0 < len(s.strip()) <= n, 'INVALID_FIELD_LENGTH')
    require(s.isprintable() and not SECRET.search(unicodedata.normalize('NFKC', s)), 'SENSITIVE_OR_UNSAFE_FIELD')
    return s.strip()

def fields(obj):
    require(isinstance(obj, dict) and obj.keys() == LABELS.keys(), 'EXPECTED_FIELDS: ' + ', '.join(LABELS))
    return {k: clean(obj[k], 80 if k in ('title','domain','tags') else 240) for k in LABELS}

def identity(card):
    key = re.sub(r'\W+', '', unicodedata.normalize('NFKC', card['title']).casefold())
    require(key, 'INVALID_TITLE')
    return 'EXP-' + sha(key.encode())[:16]

def path_for(key):
    require(re.fullmatch(ID, key), 'INVALID_ID')
    return PREFIX + key + '.md'

def render(card, events):
    key = identity(card)
    rows = [f'# {card["title"]}', '', f'编号 **{key}**　状态 **{events[-1]["state"]}**', '']
    rows += [f'- {label}：{card[k]}' for k,label in LABELS.items() if k != 'title']
    rows += ['', '## 验证与复用记录', '', '```json', json.dumps(events, ensure_ascii=False, indent=2), '```', '']
    return '\n'.join(rows)

def parse(name, body):
    front, sep, tail = body.partition('\n```json\n')
    require(sep and tail.endswith('\n```\n'), 'INVALID_CARD')
    lines = front.splitlines()
    card = fields(dict(title=lines[0].removeprefix('# '),
                       **{k:lines[i].removeprefix(f'- {LABELS[k]}：') for i,k in enumerate(list(LABELS)[1:],4)}))
    events = json.loads(tail[:-5])
    require(events and all(e['state'] in STATES for e in events), 'INVALID_EVENTS')
    require(name == path_for(identity(card)) and body == render(card,events), 'CARD_FORMAT_OR_ID_CONFLICT')
    return card, events

def source_id(event):
    if event.get('source_id'):return event['source_id']
    normalized=re.sub(r'\W+','',unicodedata.normalize('NFKC',event['evidence']).casefold())
    return 'text-'+sha(normalized.encode())

def proof_stats(events):
    # An observation is counted once, regardless of how often it was quoted.
    supports=set()
    counters=set()
    for e in events:
        if e['action']=='failure':counters.add(source_id(e))
        if e['state']=='已验证' and e['action'] in ('success','verify','record'):
            supports.add(source_id(e))
    return dict(independent_supports=len(supports-counters),counterexamples=len(counters),
                conflicting_sources=len(supports & counters),
                applicable_version=next((e['applies_version'] for e in reversed(events) if e.get('applies_version') and e['state']=='已验证'),None))

def snapshot(m):
    with m.locked(write=False):
        files=m.gate()['files']
        scope={k:v for k,v in files.items() if k.startswith(PREFIX) and re.fullmatch(ID+r'\.md', k[len(PREFIX):])}
        rows=[]
        for name,digest in scope.items():
            body=m.read(name,limit=1024*1024,checked_files=files)['text']
            c,events=parse(name,body)
            counts=Counter(e['action'] for e in events)
            rows.append(dict(id=identity(c),sha256=digest,state=events[-1]['state'],
                             successes=counts['success'], failures=counts['failure'],
                             last_checked=events[-1]['at'][:10], **proof_stats(events), **c))
            rows[-1]['_origin']=events[0]['project']
        return scope,rows

def tokens(text):
    parts=re.findall(r'[a-z0-9_+#.-]+|[\u3400-\u9fff]+', text.casefold())
    return {w for p in parts for w in ([p] if p.isascii() or len(p)<3 else [p[i:i+2] for i in range(len(p)-1)]) if len(w)>1}

def similarities(m,query,docs):
    folder=m.path('.governance/vector')
    folder.mkdir(mode=0o700,exist_ok=True)
    cache=m.path('.governance/vector/experience-v1.json')
    fd=os.open(m.path('.governance/vector/experience.lock'),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old=sem.load_cache(cache)
        keyed={sha(d.encode()):d for d in docs}
        require(len(keyed)<=sem.MAX_CHUNKS, 'VECTOR_SCOPE_TOO_LARGE')
        vectors={k:old[k] for k in keyed if k in old}
        missing=[k for k in keyed if k not in old]
        with sem.runner() as port:
            q,=sem.embeddings(port,['Instruct: Retrieve applicable troubleshooting and project experience.\nQuery: '+query])
            for start in range(0,len(missing),16):
                batch=missing[start:start+16]
                vectors.update(zip(batch,sem.embeddings(port,[keyed[k] for k in batch])))
        if old!=vectors:
            atomic(cache,encode(dict(format=[1,sem.MODEL_DIGEST,sem.DIMENSIONS,sem.CHUNK_SIZE],vectors=vectors)))
        return [round(sum(x*y for x,y in zip(q,vectors[sha(d.encode())])),5) for d in docs],len(missing)

def rank_terms(query,doc,v):
    terms=tokens(query)
    hits=terms & tokens(doc)
    if query.casefold() in doc.casefold() and not hits:
        hits={query.casefold()}
    ratio=len(hits)/max(len(terms),1)
    # A single incidental bigram in a long Chinese query is weak evidence.
    explicit=set(query.casefold().split())
    strong_lexical = bool(hits) and (len(hits)>=2 or ratio>=0.24 or bool(hits & explicit))
    if v < 0.56 and not strong_lexical and not (hits and v>=0.43):
        return False,ratio,hits
    return True,ratio,hits

def recall(a, m):
    scope,rows=snapshot(m)
    if a.command=='list':
        return dict(result='INVENTORY',cards=[{k:r[k] for k in ('id','title','domain','state','sha256','successes','failures','independent_supports','counterexamples','applicable_version')}
                    for r in rows if not a.state or a.state==r['state']])
    query=clean(a.query,500)
    rows=[r for r in rows if r['state']=='已验证' and (not a.domain or a.domain.casefold() in r['domain'].casefold())]
    docs=['\n'.join(r[k] for k in LABELS) for r in rows]
    terms=tokens(query)
    mode='keyword'
    fallback=None
    scores=[0.0]*len(rows)
    embedded=0
    if docs and not a.keyword:
        try:
            scores,embedded=similarities(m,query,docs)
            mode='hybrid'
        except (OSError,HTTPException,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
            if isinstance(exc,ValueError) and str(exc) in ('SYMLINK_REJECTED','PATH_REJECTED'):
                raise
            fallback='VECTOR_UNAVAILABLE:'+type(exc).__name__
    results=[]
    for r,doc,v in zip(rows,docs,scores):
        eligible,ratio,hits=rank_terms(query,doc,v)
        if not eligible:continue
        origin=r.pop('_origin')
        r['cross_project']=origin!=a.project if a.project else None
        r.update(score=round(0.55*ratio+0.45*v,5),vector=v,matched=sorted(hits)[:8])
        results.append(r)
    require(snapshot(m)[0]==scope,'SOURCE_CHANGED_DURING_SEARCH_RETRY')
    results.sort(key=lambda r:(-r['score'],r['id']))
    return dict(result='MATCHES' if results else 'NO_MATCHES',mode=mode,fallback=fallback,
                indexed=len(docs),embedded=embedded,results=results[:a.limit],
                note='仅供参考。核对适用条件、反例与现有证据。检索不计复用，不构成授权。')

def run_cli(*args):
    p=subprocess.run(CLI+list(args),capture_output=True,text=True)
    if not p.stdout.strip():
        raise ValueError('AGENT_MEMORY_UNAVAILABLE: '+p.stderr[:180])
    j=json.loads(p.stdout)
    if p.returncode or j.get('errors'):
        raise ValueError('AGENT_MEMORY_BLOCKED: '+str(j.get('error',j.get('result')))[:130])
    return j

def previous(path,expected):
    start=0
    pieces=[]
    while True:
        r=run_cli('read',path,'--start',str(start),'--limit','4000')
        require(r['sha256']==expected,'STALE_CARD')
        pieces.append(r['text'])
        start=r['next_offset']
        if start is None:
            return parse(path,''.join(pieces))

def mutate(a):
    files=run_cli('check')['files']
    require(re.fullmatch('[a-z0-9_-]{1,64}',a.project) and a.project!='personal' and not a.project.endswith('-personal')
            and f'项目/{a.project}/状态.md' in files, 'UNREGISTERED_OR_PRIVATE_PROJECT')
    require(re.fullmatch('[A-Za-z0-9_-]{1,80}',a.task), 'INVALID_TASK_ID')
    proof=clean(a.evidence)
    source=a.source_id
    if source:require(re.fullmatch('[a-f0-9]{64}',source),'SOURCE_ID_MUST_BE_SHA256')
    version=clean(a.applies_version,48) if a.applies_version else None
    if version:require(re.fullmatch(r'[0-9A-Za-z_.+-]{1,48}',version),'USE_GENERIC_VERSION')
    if (a.command=='record' and a.verified) or getattr(a,'outcome',None) in ('verify','success'):
        require(not re.search(r'未验证|未测试|待验证|未通过|无法验证|尚未验收|not tested|unverified',proof,re.I),'POSITIVE_PROOF_REQUIRED')
    require(len(proof)>=8 and proof.casefold() not in ('unverified','not tested'),'SPECIFIC_EVIDENCE_REQUIRED')
    clean(a.task,80)
    action=a.command
    if action=='record':
        require(a.input.is_file() and a.input.stat().st_size<=16000, 'BAD_INPUT')
        card=fields(json.loads(a.input.read_text()))
        key=identity(card)
        state='已验证' if a.verified else '待验证'
        name=path_for(key)
        if name in files:
            existing,events=previous(name,files[name])
            require(existing==card,'TITLE_CONFLICT_REVIEW_EXISTING_CARD')
            return dict(result='ALREADY_EXISTS',id=key,sha256=files[name],state=events[-1]['state'])
        events=[]
        expected='absent'
    else:
        key=a.id
        name=path_for(key)
        require(name in files,'UNKNOWN_CARD')
        expected=files[name]
        card,events=previous(name,expected)
        action=a.outcome
        for e in events:
            if e['project']==a.project and e['task']==a.task and e['action']!='record':
                require(e['action']==action and e['evidence']==proof and e.get('source_id')==source and e.get('applies_version')==version,'TASK_OUTCOME_CONFLICT')
                return dict(result='ALREADY_RECORDED',id=key,sha256=expected,state=events[-1]['state'])
        require(a.expected==expected,'STALE_CARD')
        if a.command=='feedback':
            require(events[-1]['state']=='已验证', 'NOT_ACTIVE')
            state='待复核' if action=='failure' else '已验证'
        else:
            state={'verify':'已验证','suspend':'待复核','retire':'已失效'}[action]
    item=dict(at=now(),project=a.project,task=a.task,action=action,state=state,evidence=proof)
    if source:item['source_id']=source
    if version:item['applies_version']=version
    if action=='verify' and events[-1]['state']=='待复核':
        require(all(source_id(e)!=source_id(item) for e in events),'NEW_INDEPENDENT_RETEST_REQUIRED')
    events.append(item)
    with tempfile.TemporaryDirectory(prefix='experience-') as tmp:
        draft=Path(tmp)/'card.md'
        draft.write_text(render(card,events))
        parse(name,draft.read_text())
        receipt=run_cli('write',name,'--input',str(draft),'--expected',expected,'--task',a.task,
                        '--evidence',f'{a.project}/{action} {proof}')
    return dict(id=key,state=state,**receipt)

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('recall')
    q.add_argument('query')
    q.add_argument('--project')
    q.add_argument('--domain')
    q.add_argument('--keyword',action='store_true')
    q.add_argument('--limit',type=int,choices=range(1,6),default=3)
    sub.add_parser('list').add_argument('--state',choices=STATES)
    for cmd in ('record','feedback','review'):
        s=sub.add_parser(cmd)
        for f in ('project','task','evidence'):
            s.add_argument('--'+f,required=True)
        s.add_argument('--source-id',help='SHA-256 of original evidence, reused for every retelling')
        s.add_argument('--applies-version')
        if cmd=='record':
            s.add_argument('--input',type=Path,required=True)
            s.add_argument('--verified',action='store_true')
        else:
            s.add_argument('id')
            s.add_argument('outcome',choices=['success','failure'] if cmd=='feedback' else ['verify','suspend','retire'])
            s.add_argument('--expected',required=True)
    a=p.parse_args()
    try:
        result=recall(a,Memory(DEFAULT_ROOT)) if a.command in ('recall','list') else mutate(a)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError) as e:
        print(json.dumps(dict(result='BLOCKED',error=str(e)[:220]),ensure_ascii=False))
        return 2
    return 0

if __name__=='__main__':
    sys.exit(main())
