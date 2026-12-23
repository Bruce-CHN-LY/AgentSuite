#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
src=$(pwd -P)
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
    echo "Building requires macOS on Apple silicon." >&2
    exit 1
fi
case "$#" in
    0) keep=no ;;
    1) [ "$1" = --keep-app ] || { echo "Usage: ./build.sh [--keep-app]" >&2; exit 2; }
       keep=yes ;;
    *) echo "Usage: ./build.sh [--keep-app]" >&2; exit 2 ;;
esac
out="$src/build/AgentSuite.app"
check_destination() {
    if [ -L "$src/build" ] || [ -e "$out" ] || [ -L "$out" ]; then
        echo "Refusing a linked output directory or an existing app." >&2
        exit 1
    fi
}
if [ "$keep" = yes ]; then check_destination; fi

# All generated files belong to this invocation, including the Swift module cache.
work=$(/usr/bin/mktemp -d /private/tmp/agentsuite-build.XXXXXXXX)
identity=$(/usr/bin/stat -f '%d:%i' "$work")
cleanup() {
    cd / || exit 1
    if [ ! -L "$work" ] && [ "$(/usr/bin/stat -f '%d:%i' "$work")" = "$identity" ]; then
        /bin/rm -r -- "$work"
    else
        echo "Temporary directory changed. Skipping cleanup." >&2
        exit 1
    fi
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
cd "$work"
for folder in desktop docs engine; do
    ln -s "$src/$folder" "$folder"
done
sh "$src/scripts/runtime.sh"
R="$work/build/AgentSuite.app/Contents"
"$R/Resources/runtime/bin/python3.11" -I -B "$src/scripts/bundle.py"
for unit in Seal Main; do
    bin="$unit"
    if [ "$unit" = Main ]; then bin=AgentSuite; fi
    swiftc -swift-version 5 -target arm64-apple-macosx13.0 -module-cache-path "$PWD/build/swift-cache" "desktop/$unit.swift" -o "$R/MacOS/$bin"
done
(cd build && swift -module-cache-path "$PWD/swift-cache" ../desktop/Icon.swift)
sh "$src/scripts/sign.sh"
for suite in fulltest access_test; do
    "$R/Resources/runtime/bin/python3.11" -I -B "$src/tests/$suite.py" "$R/Resources"
done
codesign --verify --strict --deep build/AgentSuite.app
if [ "$keep" = yes ]; then
    check_destination
    mkdir -p "$src/build"
    /bin/mv -n build/AgentSuite.app "$out"
    test ! -e build/AgentSuite.app
    echo "Verified app saved to $out"
else
    echo "Tests passed. Discarding this temporary build."
fi
