from pathlib import Path
import os,shutil,json,hashlib,plistlib,re,sys
sys.path.insert(0,str(Path('engine').resolve()))
import install
res=Path('build/AgentSuite.app/Contents/Resources')
dst=res/'kit'
for f in ('bridge.py','linker.py'):
    shutil.copyfile(Path('desktop')/f,res/f)
for f in ('Guide.txt','Guide.en.txt'):
    shutil.copyfile(Path('docs')/f,res/f)
(dst/'src').mkdir(parents=True,exist_ok=True)
manifest={}
# Package only the listed engine templates.
templates = (
    'agent-backup',
    'agent-console',
    'agent-dispatch',
    'agent-doctor',
    'agent-eval',
    'agent-experience',
    'agent-mcp',
    'agent-memory',
    'agent-rank-eval',
    'agent-team',
    'app.css',
    'app.js',
    'benchmark.py',
    'console.py',
    'core.sb',
    'experience.py',
    'decisions.py',
    'facts.py',
    'focus.py',
    'intent.py',
    'govern.py',
    'index.html',
    'mark.svg',
    'mcp_bridge.py',
    'memory.py',
    'ranking.py',
    'role_target.py',
    'scope_rules.py',
    'spoken.py',
    'semantic.py',
    'semantic.sb',
)
for filename in templates:
    src=Path('engine/src')/filename
    if src.is_symlink():raise ValueError(src)
    name='src/'+src.name
    shutil.copyfile(src,dst/name)
    manifest[name]=hashlib.sha256(src.read_bytes()).hexdigest()
(dst/'manifest.json').write_text(json.dumps(manifest))
for f in ('install.py','platforms_local.py'):
    shutil.copyfile(Path('engine')/f,dst/f)
(res.parent/'Info.plist').write_bytes(plistlib.dumps(dict(CFBundleIdentifier='local.agentsuite.community',CFBundleName='AgentSuite',CFBundleDisplayName='AgentSuite',CFBundleVersion=install.BUILD_NUMBER,CFBundleShortVersionString=install.VERSION,CFBundleExecutable='AgentSuite',CFBundlePackageType='APPL',CFBundleIconFile='AppIcon',LSMinimumSystemVersion='13.0',NSHighResolutionCapable=True,NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),NSDocumentsFolderUsageDescription='从你选择的资料库读取记忆和协作记录，用于本地管理或加密迁移。',NSDesktopFolderUsageDescription='保存手册和你选择的加密迁移文件。')))
