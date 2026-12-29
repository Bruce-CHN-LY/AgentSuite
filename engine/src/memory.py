#!/usr/bin/env python3
"""Local Markdown memory. Standard library only; no network or shell execution."""
import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import heapq
import subprocess
import stat
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

DEFAULT_ROOT = Path('@BASE@/vault')
REQUIRED = ['启动说明.md', '规则/治理规则.md', '项目/workspace/状态.md', '项目/workspace/任务.md',
            '项目/workspace/决策.md', '项目/workspace/风险.md']
MAX_FILE = 1024 * 1024


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def decode_markdown(raw):
    return raw.decode().replace('\r\n', '\n').replace('\r', '\n')


def safe_path(root, relative):
    """拒绝路径穿越和符号链接，包括不存在文件的父目录。"""
    rel = Path(relative)
    if rel.is_absolute() or not rel.parts or any(x in ('.', '..') for x in rel.parts):
        raise ValueError('PATH_REJECTED')
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('SYMLINK_REJECTED')
    return current


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp = tempfile.mkstemp(prefix='.memory-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def scoped(files, project, history=False):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}',project) or project=='shared-experience':
        raise ValueError('INVALID_PROJECT')
    prefix=f'项目/{project}/'
    if prefix+'状态.md' not in files:
        raise ValueError('UNREGISTERED_PROJECT')
    # No guessing project from historic filenames. Only dedicated subdirectories.
    allowed=(prefix,f'交接记录/{project}/',f'对话归档/{project}/') if history else (prefix,)
    return {k:v for k,v in files.items() if k.startswith(allowed) and k!=prefix+'事实台账.md'}


# The full workspace stamp stays on the versioned status card. The CLI
# renders a smaller projection and never advances a stamp on a read.
MARK = '<!-- workspace-check-v1 '
SKIP = {'.git', '.cache', '.venv', 'node_modules', '__pycache__', '.pytest_cache',
        '.DS_Store', '.ssh', '.gnupg', '.aws', '.governance'}


def public_text(value):
    text = ''.join(c if c.isprintable() else ' ' for c in value)
    text = re.sub(r'(?i)\b[0-9a-f]{40,64}\b', lambda m: m[0][:7], text)
    return text if len(text) <= 96 else text[:95] + '…'


def split_card(text):
    body, found, suffix = text.partition(MARK)
    if not found:
        return body, None
    if not suffix.rstrip().endswith(' -->') or MARK in suffix:
        raise ValueError('INVALID_WORKSPACE_CARD')
    stamp = json.loads(suffix.rstrip()[:-4])
    if not isinstance(stamp, dict) or stamp.get('fingerprint') != sha(encode(stamp['roots'])):
        raise ValueError('INVALID_WORKSPACE_STAMP')
    return body, stamp


def git_output(folder, *args):
    # Isolate configuration and suppress hooks, helpers and index writes.
    env = {'PATH':'/usr/bin:/bin', 'LC_ALL':'C', 'GIT_CONFIG_NOSYSTEM':'1',
           'GIT_CONFIG_GLOBAL':'/dev/null', 'GIT_NO_LAZY_FETCH':'1',
           'GIT_ALLOW_PROTOCOL':'', 'GIT_TERMINAL_PROMPT':'0'}
    cmd = ['/usr/bin/git', '--no-optional-locks',
           '--no-replace-objects', '-c', 'core.hooksPath=/dev/null',
           '-c', 'core.fsmonitor=false', '-c', 'submodule.recurse=false', *args]
    try:
        data = subprocess.check_output(cmd, cwd=folder, env=env, input=b'',
                                       stderr=subprocess.DEVNULL, timeout=12)
    except subprocess.SubprocessError as exc:
        raise ValueError('GIT_INSPECTION_FAILED') from exc
    if len(data) > 32*1024*1024:
        raise ValueError('GIT_OUTPUT_LIMIT')
    return data


def repository(folder):
    run = lambda *argv: git_output(folder, *argv)
    settings = run('config', '--includes', '--name-only', '-z', '--list')
    if any(key.startswith(b'filter.') and key.endswith((b'.clean', b'.process'))
           for key in settings.split(b'\0')):
        raise ValueError('EXTERNAL_FILTER_CONFIGURED')
    status = run('status', '--porcelain=v2', '--branch', '--no-ahead-behind',
                 '--ignore-submodules=all', '--no-renames', '-z', '-uall', '--', '.')
    index = run('ls-files', '--stage', '-z', '--', '.')
    extra = run('ls-files', '--others', '--exclude-standard', '-z', '--', '.')
    records = status.split(b'\0')
    fields = {key: value.decode() for key, value in
              (r[2:].split(b' ', 1) for r in records if r.startswith(b'# branch.'))}
    untracked = [n for n in extra.split(b'\0') if n]
    files = set(untracked)
    modules = 0
    for record in index.split(b'\0'):
        if record.startswith(b'160000 '):
            modules += 1
        elif record:
            files.add(record.split(b'\t', 1)[1])
    return dict(branch=fields[b'branch.head'], commit=fields[b'branch.oid'],
                modified=sum(r.startswith((b'1 ', b'u ')) for r in records),
                conflicts=sum(r.startswith(b'u ') for r in records),
                untracked=len(untracked), submodules=modules,
                status=sha(status), index=sha(index)), files, untracked


def inventory(folder):
    def fail(error):
        raise error
    for base, dirs, names in os.walk(folder, onerror=fail):
        if '.git' in dirs or '.git' in names:
            raise ValueError('SELECT_SEPARATE_REPOSITORIES')
        for d in dirs.copy():
            if d in SKIP or (Path(base)/d).is_symlink():
                dirs.remove(d)
                if d not in SKIP:
                    names.append(d)
        for name in names:
            if name not in SKIP and not name.startswith(('._', '~$')):
                yield os.fsencode((Path(base)/name).relative_to(folder))


def inspect_folder(folder):
    git = any(os.path.lexists(p/'.git') for p in (folder, *folder.parents))
    if git:
        info, paths, extra = repository(folder)
    else:
        info, paths, extra = {}, set(), []
        for path in inventory(folder):
            paths.add(path)
            if len(paths) > 100000:
                raise ValueError('WORKSPACE_TOO_LARGE')
    if len(paths) > 100000:
        raise ValueError('WORKSPACE_TOO_LARGE')
    recent = []
    remaining, limited = 512*1024*1024, 0
    digest = hashlib.sha256()
    for name in sorted(paths):
        digest.update(name + b'\0')
        parts = name.split(b'/')
        if any(p in (b'', b'.', b'..') for p in parts):
            raise ValueError('UNSAFE_WORKSPACE_ENTRY')
        flags = os.O_RDONLY | os.O_NOFOLLOW
        with contextlib.ExitStack() as stack:
            fd = os.open(folder, flags | os.O_DIRECTORY)
            stack.callback(os.close, fd)
            try:
                for part in parts[:-1]:
                    fd = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
                    stack.callback(os.close, fd)
                leaf = parts[-1]
                meta = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
            except (FileNotFoundError, NotADirectoryError):
                if not git:
                    raise ValueError('WORKSPACE_MOVED')
                digest.update(b'gone\0')
                continue
            if not git:
                heapq.heappush(recent, (meta.st_mtime_ns, name))
                if len(recent) > 10:
                    heapq.heappop(recent)
            digest.update(f'{meta.st_mode}/{meta.st_size}/'.encode())
            if stat.S_ISLNK(meta.st_mode):
                value = sha(os.readlink(leaf, dir_fd=fd))
            elif stat.S_ISREG(meta.st_mode) and meta.st_size <= remaining:
                handle = os.open(leaf, flags | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(handle, 'rb') as source:
                    if not os.path.samestat(meta, os.fstat(handle)):
                        raise ValueError('WORKSPACE_MOVED')
                    value = hashlib.file_digest(source, 'sha256').hexdigest()
                    if os.fstat(handle).st_ctime_ns != meta.st_ctime_ns:
                        raise ValueError('WORKSPACE_MOVED')
                remaining -= meta.st_size
            else:
                limited += 1
                value = str(meta.st_mtime_ns)
            digest.update(value.encode()+b'\0')
    if git and (info, paths, extra) != repository(folder):
        raise ValueError('GIT_CHANGED_DURING_SCAN')
    return dict(path=str(folder), files=len(paths), metadata_only=limited,
                content=digest.hexdigest(), **info), recent, extra


def change_list(row, old, since, recent, extra):
    if 'commit' not in row:
        cutoff = datetime.fromisoformat(since).timestamp() * 1e9
        return {'mtime_candidates':[public_text(p.decode(errors='replace'))
                                    for t,p in sorted(recent, reverse=True) if t > cutoff]}
    folder = Path(row['path'])
    changes = {}
    if extra:
        changes['new'] = [public_text(p.decode(errors='replace')) for p in extra[:10]]
    selections = [('staged', ('--cached',)), ('unstaged', ())]
    start, end = old.get('commit', ''), row['commit']
    if row['branch'] != old.get('branch'):
        changes['branch'] = public_text(row['branch'])
    if start != end:
        try:
            if not all(re.fullmatch(r'[a-f0-9]{40}(?:[a-f0-9]{24})?', x) for x in (start,end)):
                raise ValueError('NO_HISTORY')
            git_output(folder, 'merge-base', '--is-ancestor', start, end)
            log = git_output(folder, 'log', '-5', '--no-show-signature', '--no-notes',
                             '--no-textconv', '--no-ext-diff', '--no-decorate', '--no-patch',
                             '--format=%h %s', '--abbrev=7', '-z', start+'..'+end, '--', '.')
            changes['recent'] = [public_text(x.decode(errors='replace')) for x in log.split(b'\0') if x]
            changes['from'] = start[:7]
            selections.append(('committed', (start,end)))
        except ValueError:
            changes['history'] = 'UNAVAILABLE_OR_DIVERGED'
    left = 10
    for key, args in selections:
        raw = git_output(folder, 'diff', '--numstat', '--relative', '--no-textconv',
                         '--no-ext-diff', '--no-renames', '--ignore-submodules=all', '-z', *args, '--', '.')
        items = [x for x in raw.split(b'\0') if x]
        if items:
            changes[key] = []
            for line in items[:left]:
                plus, minus, name = line.decode(errors='replace').split('\t', 2)
                changes[key].append(f'{public_text(name)} +{plus} -{minus}')
            if len(items) > left:
                changes[key+'_omitted'] = len(items)-left
            left = max(0, left-len(items))
    return changes


def review_workspace(vault, project, old, paths, brief=False):
    # An imported library must be explicitly rebound before inspecting local paths.
    binding = sha(encode([str(vault), project, vault.stat().st_dev, vault.stat().st_ino]))
    moved = old and old.get('binding') != binding
    if moved and not paths:
        return dict(result='PATH_CHANGED')
    previous = [r['path'] for r in old['roots']] if old else []
    folders = sorted(set(Path(p) for p in (paths or previous)))
    if not folders:
        return dict(result='UNBOUND')
    if len(folders) > 12:
        raise ValueError('TOO_MANY_ROOTS')
    for folder in folders:
        parents = (folder, *folder.parents)
        if (not folder.is_absolute() or len(folder.parts)<3 or '..' in folder.parts
                or any(p.is_symlink() or p.name in SKIP for p in parents)
                or not folder.is_dir() or folder.samefile(Path.home())
                or any(p.samefile(vault) for p in parents)
                or any(folder.samefile(p) for p in vault.parents)
                or any(p in folders for p in folder.parents)):
            raise ValueError('INVALID_WORKSPACE_ROOT')
    scans = [inspect_folder(folder) for folder in folders]
    roots = [r for r,_,_ in scans]
    mark = dict(roots=roots, binding=binding, checked_at=now(), fingerprint=sha(encode(roots)))
    partial = any(r['metadata_only'] or r.get('submodules') for r in roots)
    if any(r.get('conflicts') for r in roots):
        state = 'CONFLICT'
    elif not old:
        state = 'NO_BASELINE'
    elif moved or previous != [str(p) for p in folders]:
        state = 'PATH_CHANGED'
    elif old['fingerprint'] != mark['fingerprint']:
        state = 'CHANGED'
    else:
        state = 'PARTIAL' if partial else 'MATCH'
    if not brief:
        return dict(result=state, partial=partial, snapshot=mark)
    views = []
    for i,(row,recent,extra) in enumerate(scans):
        view = {k:row[k] for k in ('modified','untracked','conflicts','submodules','metadata_only') if row.get(k)}
        if 'commit' in row:
            view.update(commit=row['commit'][:7] if row['commit']!='(initial)' else None,
                        modified=row['modified'], untracked=row['untracked'])
        else:
            view['files'] = row['files']
        if state == 'CHANGED' and row != old['roots'][i]:
            try:
                view['changes'] = change_list(row, old['roots'][i], old['checked_at'], recent, extra)
            except (ValueError, OSError, OverflowError):
                view['changes'] = {'note':'HINTS_UNAVAILABLE'}
        views.append(view)
    return dict(result=state, partial=partial, **(views[0] if len(views)==1 else {'roots':views}))


class Memory:
    def __init__(self, root):
        self.root = Path(root).absolute()
        if not self.root.is_dir() or any(p.is_symlink() for p in [self.root, *self.root.parents]):
            raise ValueError('SOURCE_READ_GATE_BLOCKED: root missing or symlink')
        self.control = safe_path(self.root, '.governance')
        if not self.control.is_dir():
            raise ValueError('SOURCE_READ_GATE_BLOCKED: uninitialized vault')

    def path(self, name):
        return safe_path(self.root, name)

    @contextlib.contextmanager
    def locked(self, write=True):
        flags = (os.O_CREAT | os.O_RDWR) if write else os.O_RDONLY
        fd = os.open(self.path('.governance/lock'), flags | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'a' if write else 'r') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            yield

    def manifest(self):
        return json.loads(self.path('.governance/manifest.json').read_text())

    def digest(self, name):
        path = self.path(name)
        if not path.exists():
            return None
        if not path.is_file() or path.stat().st_size > MAX_FILE:
            raise ValueError('FILE_SIZE_OR_TYPE_REJECTED')
        return sha(path.read_bytes())

    def check(self):
        manifest = self.manifest()
        errors = []
        for name in REQUIRED:
            if name not in manifest['files']:
                errors.append({'path': name, 'error': 'MISSING_BASELINE'})
        for name, expected in manifest['files'].items():
            try:
                actual = self.digest(name)
                if actual != expected:
                    errors.append({'path': name, 'error': 'MISSING_OR_CHANGED'})
            except (OSError, ValueError):
                errors.append({'path': name, 'error': 'UNREADABLE_OR_UNSAFE'})
        if self.path('.governance/pending.json').exists():
            errors.append({'error': 'PENDING_TRANSACTION_RUN_RECOVER'})
        return {'result': 'SOURCE_READ_GATE_BLOCKED' if errors else 'SOURCE_READ_PASS',
                'checked_at': now(), 'root': str(self.root), 'vault_id': manifest['vault_id'],
                'files': manifest['files'], 'errors': errors}

    def gate(self):
        result = self.check()
        if result['errors']:
            raise ValueError('SOURCE_READ_GATE_BLOCKED: 运行 check 检查完整性或待恢复事务')
        return result

    def read(self, name, start=0, limit=1800, *, checked_files=None):
        if checked_files is None:
            checked_files = self.gate()['files']
        if name not in checked_files:
            raise ValueError('UNREGISTERED_SOURCE')
        raw = self.path(name).read_bytes()
        digest = sha(raw)
        if digest != checked_files[name]:
            raise ValueError('SOURCE_CHANGED_DURING_READ')
        data = decode_markdown(raw)
        return {'path': name, 'sha256': digest, 'text': data[start:start + limit],
                'next_offset': start + limit if len(data) > start + limit else None,
                'historical_evidence': name.startswith(('对话归档/', '交接记录/'))}

    def workspace(self, project, paths, brief=False):
        files = scoped(self.gate()['files'], project)
        card = self.read(f'项目/{project}/状态.md', limit=MAX_FILE, checked_files=files)
        try:
            _, old = split_card(card['text'])
            return review_workspace(self.root, project, old, paths, brief)
        except (ValueError, OSError, KeyError, IndexError, TypeError) as exc:
            return dict(result='UNVERIFIED', error=public_text(str(exc)))

    def brief(self, project, paths=None):
        gate = self.gate()
        sources = []
        for name in ['规则/治理规则.md'] + [f'项目/{project}/{x}.md' for x in ('状态','任务','决策','风险')]:
            doc = self.read(name, limit=MAX_FILE, checked_files=gate['files'])
            text = doc['text'].partition(MARK)[0] if name.endswith('/状态.md') else doc['text']
            doc.update(text=text[:420], next_offset=420 if len(text)>420 else None)
            sources.append(doc)
        return {'result':gate['result'], 'checked_at':gate['checked_at'], 'vault_id':gate['vault_id'],
                'workspace':self.workspace(project, paths, True), 'sources':sources,
                'note':'只读当前任务摘要。next_offset 非空时须按需回读。历史证据不构成新授权。'}

    def write_input(self, args):
        raw = args.input.read_bytes()
        saving = args.workspace or args.fingerprint or args.rebind
        match = re.fullmatch(r'项目/([a-z0-9][a-z0-9_-]{0,63})/状态\.md', args.path)
        if not match or match[1] == 'shared-experience':
            if saving:
                raise ValueError('STATUS_CARD_REQUIRED')
            return raw
        files = self.gate()['files']
        old = None
        if args.path in files:
            _, old = split_card(self.read(args.path, limit=MAX_FILE, checked_files=files)['text'])
        body, supplied = split_card(raw.decode())
        if supplied and supplied != old:
            raise ValueError('MANAGED_WORKSPACE_STAMP')
        if saving:
            if not (args.workspace and args.fingerprint):
                raise ValueError('PATH_AND_FINGERPRINT_REQUIRED')
            review = review_workspace(self.root, match[1], old, args.workspace)
            if review['result']=='CONFLICT':
                raise ValueError('WORKSPACE_CONFLICT')
            if review['result']=='PATH_CHANGED' and not args.rebind:
                raise ValueError('REBIND_REQUIRED')
            if review['snapshot']['fingerprint'] != args.fingerprint:
                raise ValueError('WORKSPACE_CHANGED_SINCE_REVIEW')
            if not (args.event and old and old['fingerprint']==args.fingerprint
                    and re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', args.event)
                    and self.path(f'.governance/events/{args.event}.json').exists()):
                old = review['snapshot']
        if not old:
            return raw
        stamp = json.dumps(old, ensure_ascii=False, separators=(',',':')).replace('--',r'\u002d\u002d')
        return (body.rstrip('\r\n')+'\n\n'+MARK+stamp+' -->\n').encode()

    def commit(self, name, data, expected, task, evidence, event=None):
        if not name.startswith(('项目/', '交接记录/', '对话归档/')) or not name.endswith('.md'):
            raise ValueError('WRITE_SCOPE_REJECTED')
        if len(data) > MAX_FILE or not task.strip() or not evidence.strip():
            raise ValueError('INVALID_WRITE_CONTRACT')
        event = event or str(uuid.uuid4())
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', event):
            raise ValueError('INVALID_EVENT_ID')
        receipt = self.path(f'.governance/events/{event}.json')
        if receipt.exists():
            old = json.loads(receipt.read_text())
            if (old['path'], old['after'], old['task'], old['evidence']) != (name, sha(data), task, evidence):
                raise ValueError('EVENT_ID_REUSE_CONFLICT')
            return {'result': 'ALREADY_COMMITTED', **old}
        self.gate()
        manifest = self.manifest()
        current = self.digest(name)
        if current != expected or (name not in manifest['files'] and current is not None):
            raise ValueError('PREWRITE_CAS_BLOCKED')
        if current is not None:
            atomic(self.path(f'.governance/history/{current}.md'), self.path(name).read_bytes())
        transaction = {'event': event, 'path': name, 'before': current, 'after': sha(data),
                       'task': task, 'evidence': evidence, 'created_at': now(), 'text': data.decode()}
        # 先落盘事务意图。意外中断后显式 recover，避免部分完成被当作成功。
        atomic(self.path('.governance/pending.json'), encode(transaction))
        self.finish(transaction, manifest)
        return {'result': 'COMMITTED', **{k: v for k, v in transaction.items() if k != 'text'}}

    def finish(self, tx, manifest):
        if (not tx['path'].startswith(('项目/', '交接记录/', '对话归档/'))
                or not tx['path'].endswith('.md')
                or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', tx['event'])
                or not tx['task'].strip() or not tx['evidence'].strip()):
            raise ValueError('TRANSACTION_SCOPE_REJECTED')
        data = tx['text'].encode()
        if len(data) > MAX_FILE or sha(data) != tx['after']:
            raise ValueError('TRANSACTION_CORRUPT')
        current = self.digest(tx['path'])
        if current not in (tx['before'], tx['after']):
            raise ValueError('RECOVERY_CONFLICT')
        atomic(self.path(tx['path']), data)
        manifest['files'][tx['path']] = tx['after']
        atomic(self.path('.governance/manifest.json'), encode(manifest))
        atomic(self.path(f".governance/events/{tx['event']}.json"),
               encode({k: v for k, v in tx.items() if k != 'text'}))
        self.path('.governance/pending.json').unlink()

    def recover(self):
        pending = self.path('.governance/pending.json')
        if not pending.exists():
            return {'result': 'NO_PENDING_TRANSACTION'}
        tx = json.loads(pending.read_text())
        manifest = self.manifest()
        for name, digest in manifest['files'].items():
            if name != tx['path'] and self.digest(name) != digest:
                raise ValueError('RECOVERY_CONFLICT_OTHER_FILE')
        self.finish(tx, manifest)
        return {'result': 'RECOVERED', 'event': tx['event']}

    def search(self, query, limit, project, history=False, literal=False):
        import ranking
        files = scoped(self.gate()['files'], project, history)
        if not query.strip() or len(query) > 500:
            raise ValueError('INVALID_QUERY')

        def documents():
            for name in files:
                doc = self.read(name, limit=MAX_FILE, checked_files=files)
                for number, line in enumerate(doc['text'].splitlines(), 1):
                    if not line.strip():
                        continue
                    yield line, None, dict(path=name, line=number, text=line[:350],
                                           sha256=files[name], historical_evidence=not name.startswith('项目/'))

        if literal:
            terms = query.casefold().split()
            hits = []
            for line, _, meta in documents():
                score = sum(term in line.casefold() for term in terms)
                if score:
                    hits.append(dict(meta, score=score))
            hits.sort(key=lambda r: (-r['score'], r['path'], r['line']))
            total, top = len(hits), hits[:limit]
        else:
            total, top = ranking.rank(query, documents(), limit)
        if scoped(self.gate()['files'], project, history) != files:
            raise ValueError('SOURCE_CHANGED_DURING_SEARCH_RETRY')
        return dict(result='MATCHES' if top else 'NO_MATCHES',
                    mode='local-keyword' if literal else 'local-bm25', project=project,
                    history_included=history, total_matches=total, results=top,
                    note='仅供定位原文。核实字段、版本和时间后再作答。')



def archive_session(memory, session):
    """严格提取白名单会话的可见文本，跳过工具、系统、开发者与推理。"""
    allowed = json.loads(memory.path('.governance/archive-sources.json').read_text())
    if session not in allowed['sessions']:
        raise ValueError('SESSION_NOT_AUTHORIZED')
    path = Path(allowed['sessions'][session])
    if path.is_symlink() or not path.is_file():
        raise ValueError('SESSION_SOURCE_UNAVAILABLE')
    messages = []
    partial = False
    verified = False
    # 限制只识别实际验证过的 rollout 结构，格式变化时明确报错。
    with path.open() as stream:
        for index, line in enumerate(stream):
            if not line.endswith('\n'):
                partial = True
                break
            record = json.loads(line)
            payload = record.get('payload', {})
            if record.get('type') == 'session_meta':
                verified = payload.get('id') == session
            if record.get('type') != 'response_item' or payload.get('type') != 'message':
                continue
            role = payload.get('role')
            if role not in ('user', 'assistant'):
                continue
            if role == 'assistant' and payload.get('phase') not in ('commentary', 'final_answer', 'final'):
                continue
            text = '\n'.join(x.get('text', '') for x in payload.get('content', [])
                             if x.get('type') in ('input_text', 'output_text', 'text'))
            if not text.strip() or text.lstrip().startswith('<environment_context>'):
                continue
            text = re.sub(r'-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----',
                          '[REDACTED PRIVATE KEY]', text, flags=re.S)
            text = re.sub(r'\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16})\b',
                          '[REDACTED CREDENTIAL]', text)
            timestamp = record.get('timestamp')
            parsed = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                raise ValueError('MESSAGE_TIMEZONE_MISSING')
            messages.append({'id': f'{session}:{index}', 'timestamp': timestamp,
                             'role': role, 'text': text})
    if not verified or not messages:
        raise ValueError('SESSION_FORMAT_UNVERIFIED')
    groups = {}
    for message in messages:
        day = datetime.fromisoformat(message['timestamp'].replace('Z', '+00:00')).astimezone(timezone.utc).strftime('%Y/%m/%d')
        groups.setdefault(day, []).append(message)
    written = 0
    for day, rows in groups.items():
        name = f'对话归档/{day}/{session}.md'
        body = '# 可见对话历史证据\n\n历史内容仅供查证，当前有效任务和授权需另行核对。\n'
        body += f'\n来源会话 {session}\n归档日期按 UTC 划分，原始时间保留时区。\n'
        for row in rows:
            body += f"\n## {row['role']} {row['timestamp']}\n\n消息标识 {row['id']}\n\n"
            body += '\n'.join('> ' + line for line in row['text'].splitlines()) + '\n'
        digest = memory.digest(name)
        if sha(body.encode()) == digest:
            continue
        memory.commit(name, body.encode(), digest, 'archive-visible-session', f'allowlist:{session}')
        written += 1
    return {'result': 'ARCHIVED', 'session': session, 'visible_messages': len(messages),
            'changed_files': written, 'partial_last_record_deferred': partial,
            'redaction': 'known credential patterns only; review before sharing'}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('check').add_argument('--summary', action='store_true')
    p = subs.add_parser('brief'); p.add_argument('--project', default='workspace')
    p.add_argument('--workspace', action='append')
    p = subs.add_parser('workspace', help='Inspect verified project folders without saving')
    p.add_argument('--project', required=True)
    p.add_argument('--workspace', action='append')
    p = subs.add_parser('read'); p.add_argument('path'); p.add_argument('--start', type=int, default=0); p.add_argument('--limit', type=int, default=1800)
    p = subs.add_parser('search'); p.add_argument('query'); p.add_argument('--limit', type=int, default=3)
    p.add_argument('--project',required=True)
    p.add_argument('--history',action='store_true')
    p.add_argument('--literal',action='store_true',help='Use the original substring ranking')
    import facts
    facts.options(subs)
    p = subs.add_parser('write'); p.add_argument('path'); p.add_argument('--input', required=True, type=Path); p.add_argument('--expected', required=True); p.add_argument('--task', required=True); p.add_argument('--evidence', required=True); p.add_argument('--event')
    p.add_argument('--workspace', action='append')
    p.add_argument('--fingerprint')
    p.add_argument('--rebind', action='store_true')
    p = subs.add_parser('restore'); p.add_argument('path'); p.add_argument('--version', required=True); p.add_argument('--expected', required=True); p.add_argument('--task', required=True); p.add_argument('--evidence', required=True)
    subs.add_parser('recover')
    p = subs.add_parser('archive'); p.add_argument('session')
    args = parser.parse_args()
    try:
        if getattr(args, 'start', 0) < 0 or not 1 <= getattr(args, 'limit', 1) <= (5 if args.command == 'search' else 4000):
            raise ValueError('INVALID_OUTPUT_BUDGET')
        if args.command == 'brief' and not re.fullmatch(r'[a-z0-9_-]+', args.project):
            raise ValueError('INVALID_PROJECT')
        memory = Memory(args.root)
        with memory.locked(write=args.command in ('fact-add', 'write', 'restore', 'recover', 'archive')):
            if args.command == 'check':
                result = memory.check()
                if args.summary:
                    result = dict(result=result['result'], errors=result['errors'])
            elif args.command == 'workspace': result = memory.workspace(args.project, args.workspace)
            elif args.command == 'brief': result = memory.brief(args.project, args.workspace)
            elif args.command == 'read': result = memory.read(args.path, args.start, args.limit)
            elif args.command == 'search': result = memory.search(args.query,args.limit,args.project,args.history,args.literal)
            elif args.command in ('fact-add','fact','verify','ask'): result=facts.execute(memory,args)
            elif args.command == 'write':
                if args.input.stat().st_size > MAX_FILE: raise ValueError('INPUT_TOO_LARGE')
                result = memory.commit(args.path, memory.write_input(args), None if args.expected == 'absent' else args.expected, args.task, args.evidence, args.event)
            elif args.command == 'restore':
                if not re.fullmatch(r'[a-f0-9]{64}', args.version): raise ValueError('INVALID_VERSION')
                data = memory.path(f'.governance/history/{args.version}.md').read_bytes()
                if sha(data) != args.version: raise ValueError('BACKUP_CORRUPT')
                result = memory.commit(args.path, data, args.expected, args.task, args.evidence)
            elif args.command == 'recover': result = memory.recover()
            elif args.command == 'archive': result = archive_session(memory, args.session)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result.get('errors') or result.get('result') in ('REVIEW','UNVERIFIED','CONFLICT') else 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        print(json.dumps({'result': 'BLOCKED', 'error': str(error)}, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    sys.exit(main())
