#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ -f .venv/bin/activate ]; then . .venv/bin/activate; fi
python3 -B -m unittest discover -q
for test in tests/phone/test_*.js; do
  node "$test"
done
