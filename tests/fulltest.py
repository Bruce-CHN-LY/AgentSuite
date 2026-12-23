from pathlib import Path
import json,os,sys,subprocess,tempfile,sqlite3,zipfile,hashlib,shutil,urllib.request,http.cookiejar
from contextlib import closing
res=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'build/AgentSuite.app/Contents/Resources'
sys.path.insert(0,str(res))
import bridge as b
def ok(s):print('PASS',s,flush=True)
def deny(fn):
    before=b.inventory()
    selected=(b.BASE/'current').read_bytes()
    try:fn()
    except Exception as e:
        assert before==b.inventory() and selected==(b.BASE/'current').read_bytes()
        return type(e).__name__
    raise AssertionError('should reject')
with tempfile.TemporaryDirectory(dir='/private/tmp') as folder:
    p=Path(folder);b.HOME=p;b.BASE=p/'Library/Application Support/AgentSuite Community'
    os.environ['HOME']=str(p)
    os.environ.pop('CODEX_HOME',None)
    assert not b.main(dict(op='status'))['selected']
    d=b.main(dict(op='create',name='模拟原机'))
    key=d['selected'];v,s,bin,console=b.layout(key)
    assert d['roles']==9 and d['files']==10
    ok('fresh bundled installation')
    def team(role,*args):
        cmd=[bin/'agent-team','-p','workspace','-a',role,'--worker',role,*args]
        out=subprocess.run(cmd,capture_output=True,env={'HOME':str(p),'PATH':'/usr/bin:/bin'})
        if out.returncode:raise RuntimeError(out.stdout,out.stderr)
        return json.loads(out.stdout)
    conf=p/'role.json';conf.write_text(json.dumps(dict(name='核验',instructions='核对已授权文档',skills=['核验'],tools=['work','mail','memory'],mode='manual',budget=1,projects=['workspace'],enabled=True)))
    team('A00','role-set','A09','--input',conf,'--rev','0')
    art=p/'demo.md';art.write_text('fictional report 123')
    for task in ['T01','T02','T03']:
        team('A00','add',task,'--to','A03','--reviewer','A07','--title','模拟核对','--scope','虚构文本','--acceptance','检查单位')
        team('A03','claim',task,'--rev','1')
        if task=='T03':team('A03','reserve',task,'--rev','2','--path',art);continue
        team('A03','submit',task,'--rev','2','--artifact',art,'--evidence','副本可核')
        if task=='T01':team('A07','approve',task,'--rev','3','--note','已核实模拟文本')
    b.execute(bin,'agent-console','scan')
    with closing(sqlite3.connect(s/b.DBPATHS[0])) as c,c:
        c.execute("insert into dispatch_jobs(project,task,rev,original,role,mode,state,budget,timeout,context,created,updated) values('workspace','T03',2,'demo','A03','work','queued',1,60,'fiction','0','0')")
    with closing(sqlite3.connect(s/b.DBPATHS[1])) as c,c:c.execute("insert or replace into meta values('_ticket','TEST_LOGIN_CANARY')")
    (s/'clients').mkdir(exist_ok=True);(s/'clients/secret').write_text('TEST_SECRET_CANARY')
    f=p/'note.md';f.write_text('# 试验\n项目历史虚拟样本')
    cmd=['agent-memory','write','项目/workspace/决策.md','--input',f,'--expected',b.sha((v/'项目/workspace/决策.md').read_bytes()),'--task','TEST','--evidence','模拟测试']
    b.execute(bin,*cmd)
    ok('custom role, reviewed and pending artifacts, lease, queued grant, history, receipts')
    pw=os.urandom(24).hex()
    target=p/'mock.agentsuite'
    args=dict(op='export',key=key,path=str(target),password=pw,name='新机')
    b.main(args);ok('encrypted export, authenticated readback')
    deny(lambda:b.main(args));ok('refuse overwrite')
    args['op']='import'
    deny(lambda:b.main(dict(args,password=os.urandom(24).hex())));ok('wrong password retained current')
    bad=p/'bad.agentsuite'
    raw=bytearray(target.read_bytes());raw[-18]^=1;bad.write_bytes(raw)
    deny(lambda:b.main(dict(args,path=str(bad))));ok('modified ciphertext rejected')
    art.write_text('modified after export')
    restored=b.main(args);v2,s2,bin2,_=b.layout(restored['selected'])
    assert restored['roles']==10 and restored['tasks']==3 and restored['messages']>=3
    assert restored['notice']['released']==1 and restored['notice']['cancelled']==1 and restored['notice']['review']==1 and restored['notice']['mapped']==2
    assert restored['paused'] and (v2/'项目/workspace/决策.md').read_bytes()==f.read_bytes() and not (s2/'clients/secret').exists()
    assert len(list((v2/'.governance/history').iterdir())) and len(list((v2/'.governance/events').iterdir()))
    with closing(b.conn(s2/b.DBPATHS[0])) as c:
        assert c.execute("select state from dispatch_jobs").fetchone()[0]=='cancelled'
        assert c.execute("select state from tasks where id='T03'").fetchone()[0]=='blocked'
        assert c.execute("select count(*) from leases where released is null").fetchone()[0]==0
        for path, in c.execute("select artifact from tasks where state in ('done','review')"):
            assert Path(path).is_relative_to(s2) and Path(path).read_text()=='fictional report 123'
    with closing(b.conn(s2/b.DBPATHS[1])) as c:
        assert c.execute('select count(*) from drafts').fetchone()[0]>=1
        assert not c.execute("select * from meta where k='_ticket'").fetchall()
    ok('isolated restore, database integrity, artifact remapping, no sessions, no grants')
    assert b.main(dict(op='select',key=key))['selected']==key
    with closing(b.conn(s/b.DBPATHS[0])) as c:assert c.execute("select state from dispatch_jobs").fetchone()[0]=='queued'
    ok('original preserved, switch back')
    tamper=p/'invalid.zip'
    with zipfile.ZipFile(tamper,'w') as z:z.writestr('../out','BAD')
    deny(lambda:b.create('恶意路径',tamper))
    assert not (p/'out').exists()
    ok('unsafe archive rollback')
    assert json.loads(b.execute(bin2,'agent-eval'))['arms']['auto']['correct']==30
    ok('30/30 offline regression')
    cmd=[sys.executable,'-I','-B','-c',f"""import sys,pathlib;sys.path.insert(0,{str(res)!r});import bridge as b;b.BASE=pathlib.Path({str(b.BASE)!r});b.serve({restored['selected']!r})"""]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        login=json.loads(proc.stdout.readline())['url'];base,t=login.split('/#')
        browser=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        def api(obj):
            return json.load(browser.open(urllib.request.Request(base+'/api',data=b.enc(obj),headers={'Content-Type':'application/json','Origin':base,'X-Console':'1'}),timeout=12))
        assert api({'op':'login','ticket':t})['ok']
        data=api({'op':'data'})
        assert len(data['tasks'])==3 and len(data['roles'])==10
        ok('embedded console login + task and role inventory')
    finally:
        proc.stdin.close();proc.wait(timeout=12)
    # A different home with spaces, no programs, no pre-existing stores.
    old=b.BASE
    newhome=p/'Other Mac'
    newhome.mkdir()
    b.HOME=newhome;b.BASE=newhome/'Library/Application Support/AgentSuite Community'
    os.environ['HOME']=str(newhome)
    assert not b.main(dict(op='status'))['selected']
    dest=b.main(args)
    v3,s3,bin3,_=b.layout(dest['selected'])
    assert v3.is_relative_to(newhome) and dest['tasks']==3 and dest['roles']==10 and dest['paused']
    assert json.loads(b.execute(bin3,'agent-memory','brief','--project','workspace'))['sources'][3]['text']==f.read_text()
    with closing(b.conn(s3/b.DBPATHS[0])) as db:
        assert all(Path(x).is_relative_to(s3) for x, in db.execute("select artifact from tasks where state in ('done','review')"))
    assert (old/'current').read_text()==key
    ok('clean second home, changed account path with spaces, no original store required')
