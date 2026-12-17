#!/bin/sh
set -eu
raiz=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
for python in python3 python; do
    if command -v "$python" >/dev/null 2>&1 &&
        "$python" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        exec "$python" -B "$raiz/skills/court-record-map/scripts/instalar.py" "$@"
    fi
done
echo "Instale o Python 3.10 ou superior e execute o instalador novamente." >&2
exit 1
