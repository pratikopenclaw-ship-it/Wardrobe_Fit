#!/bin/bash
# Installs or updates the try-on service on the Mac (docs/OPS.md -> Try-on service).
# Run from the repo: ./tryon-service/install.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/tryon-service"
PLIST="$HOME/Library/LaunchAgents/local.wardrobe.tryon.plist"

mkdir -p "$DEST"
cp "$HERE/server.py" "$HERE/requirements.txt" "$DEST/"

if [ ! -x "$DEST/.venv/bin/python" ]; then
  /opt/homebrew/bin/python3.11 -m venv "$DEST/.venv"
fi
"$DEST/.venv/bin/pip" install -q --upgrade pip
"$DEST/.venv/bin/pip" install -q -r "$DEST/requirements.txt"

# Weights: re-use the Phase 6a download instead of fetching 16 GB again.
if [ ! -f "$DEST/weights/model_index.json" ]; then
  SPIKE="$HOME/tryon-spike/flux2/weights"
  if [ -f "$SPIKE/model_index.json" ]; then
    mv "$SPIKE" "$DEST/weights" && ln -s "$DEST/weights" "$SPIKE"
    echo "moved the weights from ~/tryon-spike (a link is left there)"
  else
    "$DEST/.venv/bin/pip" install -q huggingface_hub
    "$DEST/.venv/bin/python" - <<PY
from huggingface_hub import snapshot_download
snapshot_download("black-forest-labs/FLUX.2-klein-4B", local_dir="$DEST/weights",
    allow_patterns=["model_index.json", "LICENSE.md", "scheduler/*", "text_encoder/*",
                    "tokenizer/*", "transformer/*", "vae/*"])
PY
  fi
fi

mkdir -p "$HOME/Library/LaunchAgents"
sed "s#__HOME__#$HOME#g" "$HERE/local.wardrobe.tryon.plist" > "$PLIST"
launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

for _ in $(seq 1 30); do
  if curl -fs http://127.0.0.1:8765/health; then echo; echo "try-on service is up on port 8765"; exit 0; fi
  sleep 1
done
echo "not answering yet: see $DEST/tryon.log" >&2
exit 1
