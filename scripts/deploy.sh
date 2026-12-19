#!/bin/bash
# Deploy the committed Python service to an existing Buddy host.
set -euo pipefail
cd "$(dirname "$0")/.."
key=${1:?Provide the path to your SSH key}
host=${2:?Provide ubuntu@server}
git archive HEAD backend docs tests requirements.txt run.sh server.py | \
  ssh -o IdentitiesOnly=yes -i "$key" "$host" '
    set -eu
    root=/opt/buddy
    python=$root/venv/bin/python
    previous=$(readlink -f "$root/current")
    release=$(sudo mktemp -d "$root/releases/build-XXXXXXXX")
    sudo tar -x -C "$release" -f -
    sudo chmod 755 "$release"
    cd "$release"
    sudo -u buddy "$python" -B -m unittest discover -q
    sudo -u buddy env BUDDY_DATA_DIR=/var/lib/buddy "$python" -B -m backend.integrations.ocr
    sudo ln -sfn "$release" "$root/current"
    if sudo systemctl restart buddy && curl -fsS --retry 8 --retry-connrefused --retry-delay 1 http://127.0.0.1:8000/health; then
      echo " Active release $release"
    else
      sudo ln -sfn "$previous" "$root/current"
      sudo systemctl restart buddy
      echo "Restored $previous" >&2
      exit 1
    fi'
