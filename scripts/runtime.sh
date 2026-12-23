set -eu
R=build/AgentSuite.app/Contents/Resources
mkdir -p "$R/runtime/bin" "$R/runtime/lib" build/AgentSuite.app/Contents/MacOS
if [ -n "${AGENTSUITE_PYTHON:-}" ]; then
    P="$AGENTSUITE_PYTHON"
else
    PY=$(uv python find --managed-python --no-python-downloads 3.11.14)
    P=$(dirname "$(dirname "$PY")")
fi
test -f "$P/lib/libpython3.11.dylib" || { echo "Expected a relocatable CPython 3.11 runtime" >&2; exit 1; }
cp "$P/bin/python3.11" "$R/runtime/bin/python3.11"
cp "$P/lib/libpython3.11.dylib" "$R/runtime/lib/"
rsync -a --exclude 'site-packages/' --exclude '__pycache__/' --exclude '_tkinter*' --exclude 'ensurepip/' --exclude '*.pyc' --exclude 'config-3.11*' --exclude 'idlelib/' --exclude 'tkinter/' "$P/lib/python3.11" "$R/runtime/lib/"
"$R/runtime/bin/python3.11" -I -B -c 'import sqlite3,ssl,sys;print(sys.prefix,sqlite3.sqlite_version)'
