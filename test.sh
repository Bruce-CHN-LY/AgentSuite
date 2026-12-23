#!/bin/sh
set -eu
cd "$(dirname "$0")"
R="$PWD/build/AgentSuite.app/Contents/Resources"
codesign --verify --strict --deep build/AgentSuite.app
for suite in fulltest access_test; do
    "$R/runtime/bin/python3.11" -I -B "tests/$suite.py" "$R"
done
