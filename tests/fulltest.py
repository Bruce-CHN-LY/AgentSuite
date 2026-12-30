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
    import plistlib
    bundle = plistlib.loads((res.parent/'Info.plist').read_bytes())
    metadata = v.parent/'library.json'
    original = metadata.read_bytes()
    release = json.loads((bin.parent/'release.json').read_bytes())
    assert bundle['CFBundleShortVersionString'] == release['version'] == b.VERSION == '24.2.0'
    assert bundle['CFBundleVersion'] == b.install.BUILD_NUMBER == '2420'
    assert json.loads(original)['version'] == b.VERSION
    try:
        for previous in ('15.0.0', '18.0.0', '24.0.0', '24.1.0'):
            metadata.write_text(json.dumps(dict(json.loads(original), version=previous)))
            assert b.config(key)[0] == v
        metadata.write_text(json.dumps(dict(json.loads(original), version='999.0.0')))
        try:
            b.config(key)
        except ValueError:
            pass
        else:
            raise AssertionError('unsupported library version accepted')
    finally:
        metadata.write_bytes(original)
    ok('bundle and installation metadata agree, prior libraries remain readable')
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
    # Exercise the packaged code against an independent synthetic library.
    import benchmark, facts, semantic
    from unittest.mock import patch
    vault = p/'checks'
    mem, questions = benchmark.corpus(vault)
    ledger = facts.Ledger(mem, 'demo')
    for question in questions:
        response = ledger.ask(question['question'])
        if question['value'] is None:
            assert response['result'] == 'review' and not response['answers']
        else:
            assert response['result'] == 'confirmed'
            assert response['answers'][0]['value'] == question['value']
    assert ledger.ask('样机01外形颜色')['result'] == 'review'
    assert ledger.ask('样机01串口波特率和未登记字段两项')['result'] == 'review'
    assert ledger.ask('样机01串口波特率与样机02采样频率两项')['result'] == 'confirmed'
    assert ledger.ask('样机01串口波特率 2026-03-01', '2026-05-01')['result'] == 'review'
    assert ledger.ask('样机01串口波特率 昨天')['result'] == 'review'
    assert not facts.Ledger(mem, 'other').ask('样机26串口波特率')['answers']
    # Spoken queries may retrieve a plausible record without permission to quote it.
    import ranking
    for phrase, field in [
        ('西区多久浇一次水', '西区浇水频率'),
        ('表演安排在哪一天', '表演日期'),
        ('会所早上几点开门', '会所开放时间'),
        ('快线最晚一班车几点发车', '快线末班车发车时间'),
        ('终端充满电得等多久', '终端充电时长'),
    ]:
        assert ranking.field_match(phrase, field) == 'phrase'
    assert not ranking.field_match('北区多久浇一次水', '西区浇水频率')
    assert not ranking.field_match('会所早上几点开门', '会所关闭时间')
    docs, events = {}, []
    def event(key, value, start, replaces=()):
        ident = 'R' + str(len(events))
        name = '项目/demo/' + ident + '.md'
        body = start + ' 已确认 ' + key + '=' + value
        docs[name] = body
        events.append(dict(id=ident, source=name, quote=body, key=key, value=value,
            unit='', kind='confirmed', authority='演练组', until=None, replaces=list(replaces),
            recorded=start+'T00:00:00+00:00', sha256=hashlib.sha256(body.encode()).hexdigest(),
            **{'from': start}))
    event('公园改造进度', '勘测', '2024-02-28')
    event('公园改造进度', '铺路', '2024-03-01', ['R0'])
    event('公园建设进度', '完工', '2024-02-01')
    event('接待处退订规则', '提前一日', '2024-02-01')
    event('礼堂核载人数', '三十人', '2024-02-01')
    event('门厅负责人', '甲', '2024-02-01')
    event('储物柜材质', '钢', '2024-02-01')
    event('西厅负责人', '乙', '2024-02-01')
    event('西厅负责人直属上级', '丙', '2024-02-01')
    event('北厅关闭时间', '17:45', '2024-02-01')
    event('入口保修期限', '3年', '2024-02-01')
    docs['项目/demo/事实台账.md'] = facts.format_ledger(events)
    trial = facts.Ledger(benchmark.fixture(p/'dates',docs), 'demo')
    def check_day(q):
        return trial.ask(q, today='2024-03-01')
    past = check_day('昨天公园改造做到哪了')
    assert past['at']=='2024-02-29' and past['answers'][0]['value']=='勘测'
    assert check_day('今天公园改造进度')['answers'][0]['value']=='铺路'
    for query in ['昨天公园改造进度为什么停下了', '昨天公园改造进度 2024-03-01',
                  '昨天和前天公园改造进度', '明天公园改造进度', '昨天上午公园改造进度',
                  '公园工程做到哪了', '昨天公园改造进度与另一个字段两项']:
        assert not check_day(query)['answers']
    tentative = check_day('取消预订会扣费吗')
    assert tentative['candidates'] and not tentative['answers']
    assert tentative['confidence']=='low' and tentative['clarification']['question']
    assert check_day('礼堂核载人数')['confidence']=='high'
    for question, value in [('礼堂最多能坐多少人？','三十人'), ('储物柜是拿什么做的？','钢')]:
        result = check_day(question)
        assert result['confidence']=='medium' and result['clarification'] is None
        assert result['answers'][0]['value']==value and result['answers'][0]['evidence']
    assert not check_day('东门厅这边归谁管？')['answers']
    # Verify the role and its requested relation separately.
    for suffix in ('的联系电话？', '向谁汇报工作？', '的直属上级叫什么？', '今天请假，谁替他当班？'):
        response = check_day('门厅负责人' + suffix)
        assert response['result'] == 'review' and not response['answers']
        assert not response.get('verified_context') and response['clarification']['question']
    assert check_day('门厅负责人是谁？')['answers'][0]['value'] == '甲'
    assert check_day('西厅负责人的直属上级是谁？')['answers'][0]['value'] == '丙'
    assert not check_day('西厅负责人向谁汇报？')['answers']
    assert check_day('北厅几点闭馆？')['answers'][0]['value'] == '17:45'
    assert check_day('入口保修期限在海外合同下是多少？')['result'] == 'review'
    assert check_day('不用查门厅负责人，只查西厅负责人。')['answers'][0]['value'] == '乙'
    for module in ('focus', 'intent', 'decisions', 'scope_rules', 'spoken', 'role_target'):
        assert (bin2.parent/'lib'/(module+'.py')).is_file()
    ok('bundled role properties, scope, spoken queries and exclusions')
    assert not check_day('礼堂最多能坐多少人和缺少的两项')['answers']
    assert check_day('公园工程做到哪了')['clarification']['fields']==['公园改造进度','公园建设进度']
    assert check_day('公园建设进度')['answers'][0]['value']=='完工'
    smoke = json.loads(b.execute(bin2,'agent-eval','--stress','--projects','2','--records','100'))
    assert smoke['passed'] and smoke['scope_leaks']==0 and smoke['queries']==28
    ok('spoken fields, retrieval hints, ambiguous work streams and relative dates')
    note = benchmark.fixture(p/'lexical', {
        '项目/demo/test.md': '北区维护负责人是值班主管',
        '项目/other/test.md': '北区维护负责人是另一组',
    })
    phrase = '北区维护归谁管'
    probe = facts.Ledger(note, 'demo').ask(phrase)
    assert probe['reason']=='no_ledger' and not probe['answers']
    assert [r['path'] for r in probe['sources']]==['项目/demo/test.md']
    assert not note.search(phrase, 3, 'demo', literal=True)['results']
    with patch.object(semantic, 'runner', side_effect=OSError('offline')):
        fallback = semantic.search(note, phrase, 3, False, 'demo')
    assert fallback['fallback'].startswith('VECTOR_UNAVAILABLE')
    assert [x['path'] for x in fallback['results']] == ['项目/demo/test.md']
    assert json.loads(b.execute(bin2,'agent-memory','ask',phrase,'--project','workspace'))['result']=='review'
    assert json.loads(b.execute(bin2,'agent-memory','search','试验','--literal','--project','workspace'))['results']
    (vault/'项目/demo/Q01A.md').write_text('unregistered change')
    try:
        ledger.ask('样机01串口波特率')
    except ValueError:
        pass
    else:
        raise AssertionError('changed evidence accepted')
    ok('offline ranking, scope, dates, refusal and citation checks')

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

    # Exercise both types of handoff through the installed sandbox launcher.
    def memory(*args):
        return json.loads(b.execute(bin3, 'agent-memory', *args))
    assert memory('check', '--summary') == {'result':'SOURCE_READ_PASS','errors':[]}
    assert memory('brief')['workspace']['result']=='UNBOUND'
    folder = p/'sample repository'
    folder.mkdir()
    def vcs(*args):
        subprocess.check_call(['/usr/bin/git','-C',folder,'-c','core.hooksPath=/dev/null',
                               '-c','user.name=Example','-c','user.email=fixture',*args],
                              env={'PATH':'/usr/bin:/bin','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null'})
    vcs('init','-q','-b','main')
    source = folder/'module.txt'
    source.write_text('initial\n')
    vcs('add','module.txt')
    vcs('commit','-qm','First')
    notes = p/'documents'
    notes.mkdir()
    draft = notes/'draft.txt'
    draft.write_text('old')
    roots = ['--workspace',str(folder),'--workspace',str(notes)]
    probe = memory('workspace','--project','workspace',*roots)
    assert probe['result']=='NO_BASELINE'
    card = '项目/workspace/状态.md'
    update = p/'status.md'
    update.write_text('Test status')
    save = ['write',card,'--expected',memory('read',card,'--limit','1')['sha256'],
            '--input',str(update),'--task','review','--evidence','synthetic',*roots,
            '--fingerprint',probe['snapshot']['fingerprint']]
    draft.write_text('new')
    refused = subprocess.run([bin3/'agent-memory',*save],capture_output=True)
    assert refused.returncode==2 and json.loads(refused.stdout)['error']=='WORKSPACE_CHANGED_SINCE_REVIEW'
    draft.write_text('old')
    assert memory(*save)['result']=='COMMITTED'
    snapshot = memory('brief')
    assert snapshot['workspace']['result']=='MATCH' and 'fingerprint' not in json.dumps(snapshot)
    source.write_text('committed\n')
    vcs('add','module.txt')
    vcs('commit','-qm','Second')
    source.write_text('staged\n')
    vcs('add','module.txt')
    source.write_text('uncommitted\n')
    (folder/'new.txt').write_text('extra')
    (notes/'extra.txt').write_text('extra')
    index = (folder/'.git/index').read_bytes()
    changed = memory('brief')['workspace']
    assert changed['result']=='CHANGED' and changed==memory('brief')['workspace']
    by_type = {('commit' in item):item['changes'] for item in changed['roots']}
    assert set(by_type[True]) >= {'recent','committed','staged','unstaged','new'}
    assert by_type[False]['mtime_candidates']==['extra.txt']
    assert (folder/'.git/index').read_bytes()==index
    assert memory('check','--summary')['errors']==[]
    ok('workspace stamps, stale writes, compact hints, repeat reads and unchanged Git index')
