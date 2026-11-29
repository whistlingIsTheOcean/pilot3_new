#!/bin/sh
set -eu
cd "$(dirname "$0")"

if [ -n "${PILOT3_PYTHON:-}" ]; then
  exec "$PILOT3_PYTHON" -B -m scripts.start "$@"
fi

for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import platform, sys; sys.exit(not (platform.python_implementation() == "CPython" and (3, 11) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32))'; then
    exec "$candidate" -B -m scripts.start "$@"
  fi
done

echo 'Install 64-bit CPython 3.11, 3.12 or 3.13, or set PILOT3_PYTHON.' >&2
exit 1
