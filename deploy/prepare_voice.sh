#!/bin/bash
# Run as oculix, from the installation root. No system packages or sudo needed.
set -euo pipefail
cd /home/oculix/oculix-robot
.venv/bin/python -m pip install 'vosk==0.3.45' 'piper-tts==1.3.0'
mkdir -p data/voice
if [ ! -d data/voice/vosk-model-small-pl-0.22 ]; then
  curl --fail --location --retry 3 --max-time 300 https://alphacephei.com/vosk/models/vosk-model-small-pl-0.22.zip -o data/voice/vosk.zip.part
  .venv/bin/python - <<'PY'
from pathlib import Path
import zipfile
root = Path('data/voice').resolve()
with zipfile.ZipFile(root / 'vosk.zip.part') as archive:
    for member in archive.namelist():
        if not (root / member).resolve().is_relative_to(root):
            raise ValueError('Unsafe model archive path')
    archive.extractall(root)
(root / 'vosk.zip.part').unlink()
PY
fi
for name in pl_PL-gosia-medium.onnx pl_PL-gosia-medium.onnx.json MODEL_CARD; do
  if [ ! -s "data/voice/$name" ]; then
    curl --fail --location --retry 3 --max-time 300 "https://huggingface.co/rhasspy/piper-voices/resolve/main/pl/pl_PL/gosia/medium/$name" -o "data/voice/$name.part"
    mv "data/voice/$name.part" "data/voice/$name"
  fi
done
echo 'Polish Vosk and Piper voice are installed.'
