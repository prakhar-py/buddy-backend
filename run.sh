#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -z "${BUDDY_DATA_DIR:-}" ]; then
  if [ -d ../../work/buddy-runtime ]; then
    BUDDY_DATA_DIR="$(cd ../../work/buddy-runtime && pwd)"
  else
    BUDDY_DATA_DIR="$PWD/.runtime"
  fi
fi
export BUDDY_DATA_DIR
umask 077
if [ -f .venv/bin/activate ]; then . .venv/bin/activate; fi
if [ "${1:-}" = "--token" ]; then
  if [ ! -f "$BUDDY_DATA_DIR/client.token" ]; then echo "Run ./run.sh first, or use the BUDDY_TOKEN you configured." >&2; exit 1; fi
  cat "$BUDDY_DATA_DIR/client.token"
  exit
fi
if [ "${1:-}" = "--prepare-ocr" ]; then exec python3 -m backend.integrations.ocr; fi
exec python3 -u server.py "$@"
