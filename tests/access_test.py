import os,sys,json,subprocess,shutil,tempfile,plistlib
from pathlib import Path
res=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path('build/AgentSuite.app/Contents/Resources').resolve()
sys.path.insert(0,str(res))
import bridge as b,linker as l
def ok(msg):print('PASS',msg,flush=True)
def refuse(call):
    try:call()
    except (ValueError,FileNotFoundError):return
    raise RuntimeError('expected refusal')
def run(home):
    b.HOME=home;b.BASE=home/'Library/Application Support/AgentSuite Community'
    os.environ['HOME']=str(home);os.environ.pop('CODEX_HOME',None)
    sub=home/'.codex';sub.mkdir(mode=0o700)
    (home/'Applications/Codex.app/Contents').mkdir(parents=True)
    (home/'Applications/Codex.app/Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleName':'Codex'}))
    def api(op,**extra):return b.main(dict(op=op,key=k,**extra))
    result=b.main(dict(op='create',name='新机器测试'))
    k=result['selected'];v,s,tools,_=b.resolve(k)
    cur=(b.BASE/'current').read_bytes()
    rules=sub/'AGENTS.md'
    original=b'# personal rules\r\nhello\r\n'
    rules.write_bytes(original)
    rev=l.evaluate(b,k)['revision']
    r=api('bind',revision=rev)
    print(r['tests'],flush=True)
    assert rules.read_bytes().startswith(original) and r['access']['active'] and all(x['ok'] for x in r['tests'])
    ok('fresh connect and full local acceptance')
    def act(op):
        return l.bind(b,k,dict(op=op,revision=l.evaluate(b,k)['revision']))
    refuse(lambda:act('bind'));refuse(lambda:l.bind(b,k,dict(op='unlink',revision=rev)))
    assert rules.read_text().count(l.BEGIN)==1
    act('unlink');assert rules.read_bytes()==original
    ok('stale change refused, idempotency, exact CRLF rollback')
    act('bind')
    with rules.open('ab') as f:f.write(b'\nnew user text')
    rules.write_bytes(rules.read_bytes().replace(b'## AgentSuite',b'## custom'))
    assert l.evaluate(b,k)['canRepair']
    act('relink');act('unlink')
    assert rules.read_bytes().startswith(original) and b'new user text' in rules.read_bytes() and l.BEGIN not in rules.read_text()
    ok('managed repair preserves external edits')
    alt=sub/'AGENTS.override.md';alt.write_text('override')
    act('bind');assert l.BEGIN in alt.read_text() and l.BEGIN not in rules.read_text()
    act('unlink');assert alt.read_text()=='override'
    alt.unlink();alt.symlink_to(rules)
    refuse(lambda:act('bind'));alt.unlink()
    ok('override precedence, symlink refusal')
    rules.unlink();act('bind');act('unlink');assert not rules.exists()
    ok('no rules originally, detach removes only owned file')
    rb=home/'custom config';rb.mkdir();(rb/'config.toml').touch()
    assert api('profile',path=str(rb))['access']['path']==str(rb/'AGENTS.md')
    assert api('profile',path='')['access']['path']==str(rules)
    ok('custom Codex home and reset')
    role=(tools/'agent-team')
    role.rename(tools/'saved-role')
    assert b.main({'op':'status'})['failed']==k
    r=api('rebuild')
    assert r['selected']==k and role.exists() and all(x['ok'] for x in r['tests'][:-1])
    ok('broken tool detected, rebuilt from package')
    launch=l.launch;active=set()
    def dummy(args):
        cmd,who,*more=args
        if cmd=='bootstrap':
            job=plistlib.loads(Path(more[0]).read_bytes())
            assert job['StartInterval']==900 and job['ProgramArguments'][-1]=='scan'
            active.add(who+'/'+job['Label']);return True
        if cmd=='bootout':active.remove(who);return True
        return who in active
    l.launch=dummy
    p,_,_,_=l.spec(b,k)
    assert api('reviewOn')['access']['stop']
    assert p.exists()
    assert api('reviewOff')['access']['start'] and not p.exists()
    p.write_text('foreign')
    refuse(lambda:l.toggle(b,k,True));assert p.read_text()=='foreign'
    l.launch=launch
    ok('isolated scan, mock launchctl load/unload, foreign plist refused')
    bad=home/'model';(bad/l.MANIFEST).parent.mkdir(parents=True);(bad/l.MANIFEST).write_bytes(b'fake')
    refuse(lambda:api('model',source=str(bad)))
    assert not l.models(b,k).exists()
    ok('unverified model refused')
    if os.environ.get('MODEL_FIXTURE'):
        api('model',source=os.environ['MODEL_FIXTURE'])
        l.verify_model(b,l.models(b,k))
        ok('pinned local model copied and verified')
    assert (b.BASE/'current').read_bytes()==cur
    assert not list(b.BASE.glob('Verify-*'))
with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='test 18-') as t:run(Path(t))
