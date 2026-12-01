#!/usr/bin/env bash
# TieOffBook install: verify the interpreter and the program, create nothing, exit.
# Standard library only — there is no package to fetch and no system service to start.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "error: '$PY' was not found on PATH. Install Python 3.9+ and re-run this script." >&2
  exit 1
fi

if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "error: Python 3.9+ is required, found $("$PY" -c 'import sys; print(sys.version.split()[0])')" >&2
  exit 1
fi

"$PY" -c 'import tieoffbook; print("TieOffBook " + tieoffbook.VERSION + " imports cleanly on Python " + ".".join(map(str, __import__("sys").version_info[:3])))'
"$PY" tieoffbook.py --help >/dev/null

cat <<'DONE'
Setup complete. Nothing was installed and no data was created.

Next:
  python3 tieoffbook.py auth init      set your passphrase (at least 8 characters)
  python3 tieoffbook.py auth login     unlock the store for 12 hours
  python3 tieoffbook.py --help         the full command surface
  bash demo.sh                         a complete non-interactive demo in a temp store
DONE
