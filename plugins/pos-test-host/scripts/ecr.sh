#!/bin/sh
# Starts transactions on a POS terminal over its payment app's ECR interface. See ecr.py for usage.
# Finds a Python 3 (python3, python or the Windows py launcher) and runs ecr.py in isolated mode.
DIR=$(cd "$(dirname "$0")" && pwd)
for py in python3 python "py -3"; do
  if $py -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1; then
    exec $py -I "$DIR/ecr.py" "$@"
  fi
done
echo '{"ok": false, "problem": "Python 3.8 or later not found. Install Python 3 and make sure python3 or python is on PATH."}'
exit 3
