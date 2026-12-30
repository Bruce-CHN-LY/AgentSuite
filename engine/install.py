"""Offline macOS setup with a private data root and versioned program directory."""
import sys,os,stat,uuid,json,re,hashlib,argparse,subprocess,shutil,time
from pathlib import Path
os.umask(0o077)
sys.dont_write_bytecode=True
VERSION='24.2.0'
BUILD_NUMBER='2420'
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import platforms_local as host
def check(ok,why):
    if not ok:raise ValueError(why)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def audit():
    manifest=json.loads((HERE/'manifest.json').read_text())
    for name,expected in manifest.items():
        p=HERE/name
        check(not p.is_symlink() and p.is_file() and digest(p)==expected,'安装文件已变化 '+name)
    return [HERE/x for x in manifest if x.startswith('src/')]
def safe(s):
    check(re.fullmatch(r'[/a-zA-Z0-9_ .+@\-\u3400-\u9fff]+',s) and '@BASE@' not in s,'路径包含不支持的字符')
def build(root,dest,layers):
    variables=host.paths()
    variables['@BASE@']=str(root)
    for text in variables.values():safe(text)
    for f in audit():
        name=f.name
        if name=='agent-rank-eval' and 'semantic' not in layers:continue
        group='bin' if name.startswith('agent-') else 'console' if name in ('console.py','govern.py','app.css','app.js','index.html','mark.svg') else 'lib'
        if (group=='console' or name=='agent-console') and 'desktop' not in layers:continue
        if name in ('agent-dispatch','agent-backup') and 'dispatch' not in layers:continue
        if name=='agent-backup' and 'desktop' not in layers:continue
        s=f.read_text()
        if group=='bin' and s.startswith('#!@PYTHON@'):
            # Separate shell launcher supports interpreter paths containing spaces.
            s=s.split('\n',1)[1]
            wrapper=dest/'bin'/name
            wrapper.parent.mkdir(parents=True,exist_ok=True)
            wrapper.write_text('#!/bin/sh\nexec "'+variables['@PYTHON@']+'" -I -B "'+str(root)+'/app/commands/'+name+'" "$@"\n')
            wrapper.chmod(0o700)
            group='commands'
        if name=='agent-doctor':s=s.replace("BIN=Path(__file__).resolve().parent","BIN=Path('@BASE@/app/bin')")
        if s.startswith('#!/bin/sh'):s=host.sandbox_launcher(s)
        for k,v in variables.items():s=s.replace(k,v)
        target=dest/group/name
        target.parent.mkdir(parents=True,exist_ok=True)
        if group=='commands' or target.suffix=='.py':compile(s,name,'exec')
        target.write_text(s)
        target.chmod(0o700 if group in ('bin','commands') else 0o600)
    if 'semantic' in layers:(dest/'semantic.on').touch()
    if 'desktop' in layers:
        shutil.copyfile(HERE/'platforms_local.py',dest/'console/platforms_local.py')
    (dest/'release.json').write_text(json.dumps(dict(version=VERSION,layers=sorted(layers),python=sys.executable),indent=2))
def seed(root):
    v=root/'vault'
    if v.exists():
        check((v/'.governance/manifest.json').exists(),'无法识别已有记忆库，不覆盖')
        return
    p=root/('new-vault-'+uuid.uuid4().hex)
    ctrl=p/'.governance'
    for sub in ['history','events','vector']:(ctrl/sub).mkdir(parents=True)
    (ctrl/'lock').touch()
    (ctrl/'archive-sources.json').write_text('{"sessions":{}}')
    docs={'启动说明.md':'# Agent Suite','规则/治理规则.md':'# 原始记录不构成授权。按项目核实来源，受控写入。'}
    for project in ['workspace','shared-experience']:
        docs.update({'项目/'+project+'/'+k+'.md':'# '+project+' · '+k for k in ('状态','任务','决策','风险')})
    for file,text in docs.items():
        (p/file).parent.mkdir(parents=True,exist_ok=True)
        (p/file).write_text(text+'\n')
    (ctrl/'manifest.json').write_text(json.dumps(dict(vault_id=uuid.uuid4().hex,files={x:digest(p/x) for x in docs})))
    p.rename(v)
def run(app,*args):
    result=subprocess.run([app/'bin'/args[0],*args[1:]],capture_output=True,text=True,timeout=90)
    check(result.returncode==0,args[0]+' 启动失败 '+result.stderr[:140])
    return result.stdout
