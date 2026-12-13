#!/usr/bin/env bash
set -euo pipefail
cd /opt/scene-studio
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq portaudio19-dev libsox-dev ffmpeg
mkdir -p vendors /opt/dlami/nvme/scene-models /opt/dlami/nvme/scene-uv-cache
if [ ! -d vendors/fish-speech ]; then git clone https://github.com/fishaudio/fish-speech.git vendors/fish-speech; fi
git -C vendors/fish-speech checkout 541566932abbaebcb0a40e562a1f846738383f38
chown -R ubuntu:ubuntu vendors/fish-speech /opt/dlami/nvme/scene-models /opt/dlami/nvme/scene-uv-cache
sudo -u ubuntu env UV_PROJECT_ENVIRONMENT=/opt/dlami/nvme/scene-fish-env UV_CACHE_DIR=/opt/dlami/nvme/scene-uv-cache /home/ubuntu/.local/bin/uv sync --directory vendors/fish-speech --python 3.12 --extra cu128 --frozen
sudo -u ubuntu .venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
for repo, revision in [('fishaudio/drama-3','b2b5ee998034b2975720906c815e7fb0e9f007bd'), ('fishaudio/s2-pro','1de9996b6be38b745688de084d87a5633f714e4e')]:
    snapshot_download(repo, revision=revision, cache_dir='/opt/dlami/nvme/scene-models', ignore_patterns=['*.md','*.png','*.jpg'], max_workers=4)
    print('FISH_MODEL_CACHED',repo,flush=True)
PY
echo FISH_RUNTIME_READY
