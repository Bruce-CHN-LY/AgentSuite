"""Use a temporary LaunchAgent with no persistent plist or networking."""
from pathlib import Path
import sys,tempfile,os,time,json,subprocess,plistlib
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import bridge as b,linker as l
with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='as18-') as t:
    b.HOME=Path(t);b.BASE=b.HOME/'Library/Application Support/AgentSuite Community'
    os.environ['HOME']=t
    os.environ.pop('CODEX_HOME',None)
    r=b.main(dict(op='create',name='临时复盘'))
    key=r['selected'];tools=b.config(key)[2]
    p,_,domain,label=l.spec(b,key)
    assert p.is_relative_to(b.HOME) and not l.launch(['print',domain+'/'+label])
    try:
        l.toggle(b,key,True)
        assert l.launch(['print',domain+'/'+label])
        print('PASS temporary job registered',flush=True)
        for _ in range(35):
            meta=subprocess.run(['/bin/launchctl','print',domain+'/'+label],text=True,capture_output=True).stdout
            if 'last exit code = 0' in meta:break
            time.sleep(0.7)
        else:
            print([a.strip() for a in meta.splitlines() if 'exit code' in a or 'runs =' in a]);raise ValueError('job did not exit cleanly')
        assert l.health(b,tools)
        print('PASS launchd executed local scan with exit code 0',flush=True)
        l.toggle(b,key,False)
    finally:
        if l.launch(['print',domain+'/'+label]):l.launch(['bootout',domain+'/'+label])
        assert not l.launch(['print',domain+'/'+label])
        print('PASS launchd test teardown',flush=True)
