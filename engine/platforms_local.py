"""Host adapters fail closed. Only the macOS backend is qualified for this installer."""
import os,sys,shutil,platform,subprocess,contextlib
from pathlib import Path
def require_host():
    if sys.platform!='darwin':raise RuntimeError('该包仅支持 macOS，未提供此系统的沙箱及服务适配。')
    if sys.version_info<(3,11):raise RuntimeError('Python 3.11+ required')
    sandbox=Path('/usr/bin/sandbox-exec')
    if not os.access(sandbox,os.X_OK):raise RuntimeError('缺少可用沙箱，已停止')
    subprocess.run([sandbox,'-p','(version 1)(allow default)(deny network*)(deny file-write*)','/usr/bin/true'],check=True)
@contextlib.contextmanager
def exclusive(root):
    import fcntl
    with (root/'install.lock').open('a') as fh:
        fcntl.flock(fh,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def paths():
    return {'@PYTHON@':sys.executable,'@USER_HOME@':str(Path.home()),
            '@CODEX@':shutil.which('codex') or '/opt/homebrew/bin/codex',
            '@OLLAMA@':shutil.which('ollama') or '/Applications/Ollama.app/Contents/Resources/ollama'}
def sandbox_launcher(script):
    return script.replace('/usr/bin/sandbox-exec','"/usr/bin/sandbox-exec"')
