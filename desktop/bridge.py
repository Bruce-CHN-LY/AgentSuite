"""AgentSuite desktop service. Only user-initiated actions, via a private pipe."""
import contextlib,datetime,fcntl,hashlib,json,os,re,shutil,sqlite3,subprocess,sys,tempfile,uuid,zipfile,secrets,threading,stat,unicodedata
from pathlib import Path
from contextlib import closing
os.umask(0o077)
RES=Path(__file__).resolve().parent
KIT=RES/'kit'
sys.path[:0]=[str(KIT),str(KIT/'src')]
sys.path.insert(0,str(RES))
import install, memory, linker
HOME=Path.home().resolve()
BASE=HOME/'Library/Application Support/AgentSuite Community'
DBPATHS=('database/agents.db','governance/reviews.db')
TABLES=(('roles','profiles','tasks','edges','events','messages','requests','leases','dispatch_settings','dispatch_jobs','dispatch_runs'),('drafts','reports'))
VERSION=install.VERSION
MAX=512*1024**2
sha=lambda b:hashlib.sha256(b).hexdigest()
def check(v,n):
    if not v:raise ValueError(n)
def safe(p):
    check(p.is_absolute() and p.resolve()==p and not any(x.is_symlink() for x in [p,*p.parents]),'路径必须是真实目录，不能含有符号链接。')
    return p
def private(p):
    safe(p).mkdir(parents=True,exist_ok=True,mode=0o700)
    check(p.stat().st_uid==os.getuid() and p.stat().st_mode&0o077==0,'资料目录需要当前用户独占。')
    return p
def plain(p,maxsize=MAX):
    safe(p)
    check(p.is_file() and p.stat().st_size<=maxsize,'文件缺失、过大或类型不符。')
    return p
def read(p,limit=MAX):return plain(p,limit).read_bytes()
def enc(v):return json.dumps(v,ensure_ascii=False,allow_nan=False).encode()
def stamp():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def execute(folder,*cmd):
    p=subprocess.run([folder/cmd[0],*cmd[1:]],capture_output=True,timeout=120)
    check(p.returncode==0,cmd[0]+' 未通过检查。请先检查运行环境、来源版本或目录权限。')
    return p.stdout
def resolve(k):
    check(re.fullmatch('[a-f0-9]{32}',k),'无效资料库')
    root=BASE/'Stores'/k
    return root/'vault',root/'system',root/'app/bin',root/'app/console'
def inventory():
    libs=[]
    for p in sorted((BASE/'Stores').glob('*/library.json')):
        if re.fullmatch('[a-f0-9]{32}',p.parent.name):
            meta=json.loads(read(p,32768));libs.append(dict(key=p.parent.name,name=meta['name']))
    return libs
def remember(k):
    check(k in [x['key'] for x in inventory()],'资料库未登记')
    memory.atomic(BASE/'current',k.encode())
def conn(path):
    c=sqlite3.connect(plain(path).as_uri()+'?mode=ro',uri=True,timeout=5)
    c.execute('pragma trusted_schema=off');c.execute('begin')
    return c
def layout(k):
    v,s,b,c=resolve(k)
    for d in [v,s,b,c]:safe(d)
    return v,s,b,c
def config(k):
    v,s,b,c=layout(k)
    check(json.loads(read(v.parent/'library.json'))['version'] in ('15.0.0','18.0.0','24.0.0','24.1.0',VERSION),'资料版本不兼容')
    return v,s,b,c
def doctor(k):
    v,s,b,c=config(k)
    checks=json.loads(execute(b,'agent-doctor'))['checks']
    gate=json.loads(execute(b,'agent-memory','check'))
    check(gate['result']=='SOURCE_READ_PASS','受管文档校验失败。')
    projects=sorted({x.split('/')[1] for x in gate['files'] if re.fullmatch('项目/[^/]+/状态.md',x)})
    with closing(conn(s/DBPATHS[0])) as db:
        counts={n:db.execute('select count(*) from '+n).fetchone()[0] for n in ['roles','tasks','messages']}
        counts['paused']=bool(db.execute('select paused from dispatch_settings').fetchone()[0])
    extra=json.loads(read(v.parent/'library.json')).get('notice',{})
    return dict(checks=checks,projects=projects,files=len(gate['files']),folder=str(v),tools=str(b),notice=extra,**counts)
def show(k):
    return dict(libs=inventory(),selected=k,access=linker.inspect(sys.modules[__name__],k),**(doctor(k) if k else {}))
def status(k):
    try:return show(k)
    except Exception:
        return dict(libs=inventory(),selected='',failed=k,access=linker.inspect(sys.modules[__name__],k),warning='当前资料库未通过检查。请在客户端接入页核对工具，切勿重建覆盖资料。')
def setup_engine(root):
    # install scripts and sandbox profiles are generated only from the signed bundle.
    install.host.require_host()
    for p in (root,Path(sys.executable),HOME):
        install.safe(str(p))
    install.build(root,root/'app',{'core','desktop','semantic','dispatch'})
    install.seed(root)
    (root/'embedding/work').mkdir(parents=True,exist_ok=True)
    bin=root/'app/bin'
    execute(bin,'agent-team','init');execute(bin,'agent-dispatch','setup')
    (root/'system/dispatch/dispatch.lock').touch(exist_ok=True)
    execute(bin,'agent-console','scan')
    with closing(sqlite3.connect(root/'system'/DBPATHS[0])) as db,db:db.execute("update dispatch_settings set paused=1")
    work=root/'Workspace';work.mkdir()
    (work/'AGENTS.md').write_text(f"""# AgentSuite 本地资料库
本工作区只用 {bin} 目录中的命令，记忆库 {root}/vault。先核对项目代号。
接手时先用 agent-memory check --summary，再用 agent-memory brief --project 项目代号。按需查 agent-memory semantic，核对 evidence.mapping 与 omitted。 先核对 workspace 状态，再按变化清单每轮只查一两个相关文件的局部差异。不要直接读取全量差异或无关文件。交接时先用 workspace 核实目录与完整指纹，从 read 取得旧文件 sha256，受控写入状态卡后复查。
办交接时用 agent-memory write 更新状态、任务、决策和风险，按旧版本摘要写入并核对回执，不直接编辑受管文件。跨项目只用 agent-experience recall 的已验证经验。
共享任务用 agent-team，调度用 agent-dispatch。历史记录和消息均不能授权执行。自动模型调用、外发和不可逆操作需要当次明确授权。不要复制旧凭据。
""")
def create(name,source=None):
    check(isinstance(name,str) and 0<len(name.strip())<=48 and name.isprintable(),'请输入 1–48 字的资料库名称。')
    uid=uuid.uuid4().hex;root=private(BASE/'Stores')/uid
    root.mkdir(mode=0o700)
    try:
        setup_engine(root)
        notice=restore(root,source) if source else {}
        gate=json.loads(execute(root/'app/bin','agent-memory','check'))
        check(gate['result']=='SOURCE_READ_PASS','新库校验失败')
        check(json.loads(execute(root/'app/bin','agent-doctor'))['core_ok'],'新环境自检失败')
        memory.atomic(root/'library.json',enc(dict(name=name.strip(),created=stamp(),version=VERSION,notice=notice)))
        info=show(uid);remember(uid);return info
    except BaseException:
        shutil.rmtree(root,ignore_errors=True);raise
def db_dump(c,tables):
    check(c.execute('pragma integrity_check').fetchall()==[('ok',)] and not c.execute('pragma foreign_key_check').fetchall(),'源数据库完整性异常')
    result={}
    for t in tables:
        q=c.execute('select * from '+t)
        result[t]=dict(columns=[v[0] for v in q.description],rows=q.fetchall())
    return result
def snapshot(k,dest):
    v,s,b,c=config(k)
    checks=json.loads(execute(b,'agent-memory','check'))
    check(checks['result']=='SOURCE_READ_PASS','原库校验不通过')
    files={};total=0
    with contextlib.ExitStack() as stack,zipfile.ZipFile(dest,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for lock,mode in [(s/'dispatch/dispatch.lock',fcntl.LOCK_EX),(v/'.governance/lock',fcntl.LOCK_SH)]:
            if lock.name=='dispatch.lock' and not lock.exists():
                check(not (s/'dispatch').exists(),'未找到调度锁，请核对原安装。')
                continue
            f=stack.enter_context(plain(lock).open('rb'))
            fcntl.flock(f,mode|fcntl.LOCK_NB)
        dbs=[stack.enter_context(closing(conn(s/p))) for p in DBPATHS]
        def put(n,raw):
            nonlocal total
            total+=len(raw)
            check(total<MAX-1048576 and len(files)<30000 and n not in files,'资料包过大或文件重名，请分批整理。')
            z.writestr(n,raw);files[n]=sha(raw)
        def copy(n,p):put(n,read(p))
        for i,tables in enumerate(TABLES):put('db'+str(i)+'.json',enc(db_dump(dbs[i],tables)))
        ctrl=v/'.governance';m=json.loads(read(ctrl/'manifest.json'))
        check(m['files']==checks['files'] and not (ctrl/'pending.json').exists(),'记忆版本刚刚变化，请重试。')
        put('vault/.governance/manifest.json',enc(dict(files=m['files'],vault_id=m['vault_id'])))
        for n,h in m['files'].items():
            check(n.endswith('.md') and not n.startswith('.') and not n.startswith('/'),'不支持的记忆路径')
            data=read(memory.safe_path(v,n),1048576);check(sha(data)==h,'受管资料与摘要不一致');put('vault/'+n,data)
        for folder in ('history','events'):
            for p in safe(ctrl/folder).rglob('*'):
                safe(p)
                if p.is_file() and p.name!='.DS_Store':
                    check(p.parent==ctrl/folder,'发现不支持的历史目录。')
                    if folder=='history':
                        check(re.fullmatch('[a-f0-9]{64}[.]md',p.name) and sha(read(p))==p.stem,'历史版本不完整，请在原机检查。')
                    else:
                        check(re.fullmatch('[a-zA-Z0-9_-]+[.]json',p.name),'存在无法识别的回执。')
                        json.loads(read(p))
                    copy('vault/'+str(p.relative_to(v)),p)
        for part in ['artifacts','dispatch/results']:
            for p in safe(s/part).glob('*'):
                if not p.is_file():continue
                if re.fullmatch('[a-f0-9]{64}|[a-f0-9]{32}\\.md',p.name):copy('system/'+part+'/'+p.name,p)
        meta=dict(format=1,created=stamp(),files=files)
        check(len(enc(meta))<8*1024**2,'清单过大')
        z.writestr('transfer.json',enc(meta))
    return len(files)
def unpack(z):
    names=z.infolist();keys=[f.filename for f in names]
    check(len(names)<=30001 and sum(f.file_size for f in names)<=MAX+8*1024**2,'迁移内容超过上限。')
    check(len(set(unicodedata.normalize('NFC',k).casefold() for k in keys))==len(keys),'文件名冲突')
    for f in names:
        parts=f.filename.split('/')
        check(not any(x in ('','.','..') or '\\' in x or not x.isprintable() for x in parts) and not stat.S_ISLNK(f.external_attr>>16),'拒绝异常文件路径')
    info=json.loads(z.read('transfer.json'))
    check(info['format']==1 and set(keys)==set(info['files'])|{'transfer.json'},'迁移格式不匹配')
    for key,h in info['files'].items():check(sha(z.read(key))==h,'资料摘要错误')
    return info
def populate(root,index,data):
    tables=TABLES[index]
    check(set(data)==set(tables),'协作数据表不匹配')
    with closing(sqlite3.connect(root/'system'/DBPATHS[index])) as c,c:
        c.execute('pragma trusted_schema=off');c.execute('pragma foreign_keys=on')
        for t in reversed(tables):c.execute('delete from '+t)
        for t in tables:
            fields=[r[1] for r in c.execute('pragma table_info('+t+')')]
            check(fields==data[t]['columns'],'数据结构不兼容 '+t)
            c.executemany('insert into '+t+' values('+','.join('?'*len(fields))+')',data[t]['rows'])
        note={}
        if index==0:
            check(c.execute('update dispatch_settings set paused=1,last_poll=NULL where id=1').rowcount==1,'缺少调度配置')
            note['cancelled']=c.execute("update dispatch_jobs set state='cancelled',run_id=NULL,deadline=NULL,note='迁移停派' where state in ('queued','running','help','deciding','human','consult')").rowcount
            note['released']=c.execute("update leases set released=?,reason='迁移释放' where released is null",(stamp(),)).rowcount
            # Keep a formerly blocked task blocked; the new owner can be assigned by A00.
            note['review']=c.execute("update tasks set owner='migration-hold',state='blocked',rev=rev+1,note='待总控重新分配。'||note where state in ('running','blocked')").rowcount
            c.execute("update tasks set owner='migration-hold' where state='review'")
            note['mapped']=0
            for proj,tid,art,rev,state in c.execute("select project,id,artifact,rev,state from tasks where state in ('review','done')").fetchall():
                row=c.execute("select detail from events where project=? and task=? and action='artifact_bound' order by id desc limit 1",(proj,tid)).fetchone()
                check(row,'交付物缺少绑定记录，请在原机核对。')
                binding=json.loads(row[0]);digest=binding['digest']
                check(binding['rev']==rev-int(state=='done'),'成果版本不对应')
                if binding['kind']=='receipt':
                    check(art.startswith('receipt:') and sha(art.encode())==digest,'回执不对应');continue
                check(binding['kind']=='file' and re.fullmatch('[0-9a-f]{64}',digest),'缺少成果摘要')
                target=root/'system/artifacts'/digest
                check(sha(read(target,16*1024**2))==digest,'成果副本不完整')
                c.execute('update tasks set artifact=? where project=? and id=?',(str(target),proj,tid))
                note['mapped']+=1
            for (detail,) in c.execute("select detail from events where action='artifact_bound'"):
                obj=json.loads(detail)
                if obj['kind']=='file':
                    check(re.fullmatch('[0-9a-f]{64}',obj['digest']) and (root/'system/artifacts'/obj['digest']).is_file(),'缺少历史成果副本')
        else:
            c.execute('delete from meta')
        check(c.execute('pragma integrity_check').fetchall()==[('ok',)] and not c.execute('pragma foreign_key_check').fetchall(),'恢复数据完整性异常')
        return note

def restore(root,source):
    with zipfile.ZipFile(source) as z:
        info=unpack(z)
        mp='vault/.governance/manifest.json'
        m=json.loads(z.read(mp));files=m['files']
        check(isinstance(files,dict) and files and isinstance(m['vault_id'],str),'无效的记忆清单')
        for n,h in files.items():
            check(n.endswith('.md') and not n.startswith('.') and info['files'].get('vault/'+n)==h,'项目文档缺失或版本不匹配')
        seed=json.loads((root/mp).read_bytes())
        external=[]
        for n in info['files']:
            if n in ('db0.json','db1.json',mp):continue
            data=z.read(n)
            if n.startswith('vault/') and n[6:] in files:
                check(len(data)<=1048576,'项目文档过大');data.decode()
                if re.search(rb'/(?:Users|Volumes)/',data):external.append(n[6:])
            elif re.fullmatch(r'vault/\.governance/history/[a-f0-9]{64}\.md',n):
                check(Path(n).stem==sha(data),'历史版本异常')
            elif re.fullmatch(r'vault/\.governance/events/[a-zA-Z0-9_-]+\.json',n):
                json.loads(data)
            elif re.fullmatch('system/artifacts/[a-f0-9]{64}',n):check(Path(n).name==sha(data),'成果损坏')
            elif re.fullmatch(r'system/dispatch/results/[0-9a-f]{32}\.md',n):pass
            else:raise ValueError('包含未许可的资料类型')
            memory.atomic(memory.safe_path(root,n),data)
        check(all(n in files for n in memory.REQUIRED[:2]),'缺少规则文档')
        added=0
        for n,h in seed['files'].items():
            if n not in files:
                files[n]=h;added+=1
        memory.atomic(root/mp,enc(dict(vault_id=m['vault_id'],files=files)))
        notes=populate(root,0,json.loads(z.read('db0.json')))
        populate(root,1,json.loads(z.read('db1.json')))
        notes.update(added=added,paths=len(external),source=len(files)-added)
        memory.atomic(root/'migration.json',enc(dict(summary=notes,review=external,created=stamp())))
        return notes

def transfer(a):
    k=a.get('key','');target=Path(a['path']);pw=a['password'].encode('utf-8')
    check(len(a['password'])>=12 and len(pw)<=4096,'请使用至少 12 个字符的密码。')
    check(target.suffix.lower()=='.agentsuite','请使用 .agentsuite 扩展名')
    exporting=a['op']=='export'
    seal=RES.parent/'MacOS/Seal'
    # main() owns the process lock. Remove only our own interrupted plaintext files.
    for d in BASE.glob('transfer-*'):
        if d.is_symlink() or not d.is_dir() or not re.fullmatch('transfer-[0-9a-z_]{8}',d.name):continue
        if d.stat().st_uid!=os.getuid() or d.stat().st_mode&0o077:continue
        marker=d/'.agentsuite-plaintext'
        if not marker.is_file() or marker.is_symlink() or marker.read_bytes()!=b'v15':continue
        for f in ('plain.zip','check','.agentsuite-plaintext'):
            p=d/f
            if p.is_file() and not p.is_symlink():p.unlink()
        with contextlib.suppress(OSError):d.rmdir()
    with tempfile.TemporaryDirectory(dir=BASE,prefix='transfer-') as tmp:
        (Path(tmp)/'.agentsuite-plaintext').write_bytes(b'v15')
        plainfile=Path(tmp)/'plain.zip'
        if exporting:
            check(not os.path.lexists(target),'已存在同名文件，请另选名称。')
            cnt=snapshot(k,plainfile)
            check(plainfile.stat().st_size<=MAX,'迁移包超过 512 MiB。')
            with tempfile.TemporaryDirectory(dir=target.parent,prefix='.agentsuite-') as output:
                sealed=Path(output)/'encrypted'
                subprocess.run([seal,'seal',plainfile,sealed],input=pw,check=True,timeout=120)
                test=Path(tmp)/'check'
                subprocess.run([seal,'open',sealed,test],input=pw,check=True,timeout=120)
                check(hashlib.file_digest(test.open('rb'),'sha256').digest()==hashlib.file_digest(plainfile.open('rb'),'sha256').digest(),'导出后解密校验失败')
                with zipfile.ZipFile(test) as z:unpack(z)
                # Exclusive copy also works on removable disks without hard links.
                with target.open('xb') as dst, sealed.open('rb') as src:
                    shutil.copyfileobj(src,dst);dst.flush();os.fsync(dst.fileno())
                check(hashlib.file_digest(target.open('rb'),'sha256').digest()==hashlib.file_digest(sealed.open('rb'),'sha256').digest(),'目标文件校验失败')
            return dict(message=f'已导出并回读校验 {cnt} 项数据。请将密码与文件分开保存。')
        check(target.is_file() and not target.is_symlink() and target.stat().st_size<=MAX+64,'迁移文件无效或过大')
        check(subprocess.run([seal,'open',target,plainfile],input=pw,timeout=120).returncode==0,'密码不正确，或文件损坏。原资料库未变更。')
        return create(a['name'],plainfile)
def serve(k):
    v,s,b,c=config(k)
    sys.path.insert(0,str(c))
    import console
    server=console.Server(('127.0.0.1',0),console.Handler)
    console.PORT=server.server_port
    console.ADDR='127.0.0.1:'+str(console.PORT)
    console.ORIGIN='http://'+console.ADDR
    secret=secrets.token_urlsafe(32)
    def login(t):
        nonlocal secret
        check(secret and secrets.compare_digest(secret,t),'登录已失效')
        secret=None
        token=secrets.token_urlsafe(32)
        console.SESSIONS[token]=console.time.time()+3600*12
        return token
    console.login=login
    if not linker.service(sys.modules[__name__],k).get('stop'):
        threading.Thread(target=console.loop,daemon=True).start()
    def done():
        sys.stdin.buffer.read()
        server.shutdown()
    threading.Thread(target=done,daemon=True).start()
    print(json.dumps(dict(url=console.ORIGIN+'/#'+secret)),flush=True)
    server.serve_forever()

def main(a):
    private(BASE)
    op=a['op'];k=a.get('key','')
    if op=='serve':return serve(k)
    with install.host.exclusive(BASE):
        libs=inventory();ids=[i['key'] for i in libs]
        if op=='status':
            saved=(BASE/'current').read_text() if (BASE/'current').exists() else ''
            k=saved if saved in ids else (ids[0] if ids else '')
            return status(k)
        if op in linker.OPS:
            check(k in ids,'请选择资料库。')
            response=linker.action(sys.modules[__name__],k,a)
            return dict(status(k),**response)
        if op=='create':return create(a['name'])
        if op=='import':return transfer(a)
        check(k in ids,'请先选择有效资料库。')
        if op=='select':
            result=status(k)
            if result['selected']:remember(k)
            return result
        if op=='export':return transfer(a)
        if op=='brief':
            p=a['project']
            check(re.fullmatch('[A-Za-z0-9_-]{1,64}',p) and p not in ('personal','shared-experience') and not p.endswith('-personal'),'个人及共享资料请使用专用入口。')
            return json.loads(execute(config(k)[2],'agent-memory','brief','--project',p))
        raise ValueError('未知操作')
if __name__=='__main__':
    try:
        result=main(json.loads(sys.stdin.buffer.readline()))
        if result is not None:print(json.dumps(result,ensure_ascii=False))
    except Exception as e:
        error=str(e) if isinstance(e,ValueError) else ('另一个操作进行中，请稍后再试。' if isinstance(e,BlockingIOError) else '操作未完成。请检查资料格式、文件权限和可用空间。')
        print(json.dumps(dict(error=error,kind=type(e).__name__),ensure_ascii=False))
        sys.exit(2)
