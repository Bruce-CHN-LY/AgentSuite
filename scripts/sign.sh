set -eu
APP=build/AgentSuite.app
R="$APP/Contents/Resources"
"$R/runtime/bin/python3.11" -I -B - <<'PY'
import struct
from pathlib import Path
def block(tag,data):return struct.pack('>4sI',tag.encode(),len(data)+8)+data
data=b''
for i,size in enumerate((16,32,128,256,512)):
    for j,suffix in enumerate(('','@2x')):
        t=[['icp4','icp5','ic07','ic08','ic09'],['ic11','ic12','ic13','ic14','ic10']][j][i]
        data+=block(t,Path(f'build/Agent.iconset/icon_{size}x{size}{suffix}.png').read_bytes())
Path('build/AgentSuite.app/Contents/Resources/AppIcon.icns').write_bytes(block('icns',data))
PY
find "$R/runtime" -type f \( -name '*.so' -o -name '*.dylib' -o -name 'python3.11' \) -exec codesign --force --sign - --timestamp=none {} \;
codesign --force --sign - --timestamp=none "$APP/Contents/MacOS/Seal"
codesign --force --sign - --timestamp=none "$APP"
codesign --verify --deep --strict --verbose=1 "$APP"
