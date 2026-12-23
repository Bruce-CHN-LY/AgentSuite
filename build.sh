#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
    echo "Building requires macOS on Apple silicon." >&2
    exit 1
fi
if [ -e build/AgentSuite.app ]; then
    echo "Move the previous build/AgentSuite.app aside before rebuilding." >&2
    exit 1
fi
sh scripts/runtime.sh
R=build/AgentSuite.app/Contents
"$R/Resources/runtime/bin/python3.11" -I -B scripts/bundle.py
for unit in Seal Main; do
    bin="$unit"
    if [ "$unit" = Main ]; then bin=AgentSuite; fi
    swiftc -swift-version 5 -target arm64-apple-macosx13.0 -module-cache-path "$PWD/build/swift-cache" "desktop/$unit.swift" -o "$R/MacOS/$bin"
done
(cd build && swift -module-cache-path "$PWD/swift-cache" ../desktop/Icon.swift)
sh scripts/sign.sh
echo "Built build/AgentSuite.app"
