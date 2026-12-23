#!/bin/sh
set -eu
# Always test a new disposable build. Never use an installed app or an earlier export.
exec /bin/sh "$(dirname "$0")/build.sh"
