#!/usr/bin/env bash
set -euo pipefail
cd /opt/scene-studio
export PATH="$HOME/.local/bin:$PATH"
mkdir -p vendors
if [ ! -d vendors/LatentSync/.git ]; then git clone https://github.com/bytedance/LatentSync.git vendors/LatentSync; fi
git -C vendors/LatentSync checkout a229c3948406bc2cf6eaf4873e662e70c6a04746
uv python install 3.10
if [ ! -d lipsync-env ]; then uv venv --python 3.10 lipsync-env; fi
uv pip install --python lipsync-env/bin/python -r vendors/LatentSync/requirements.txt
HF_HOME=/opt/scene-studio/data/models lipsync-env/bin/python - <<'PY'
from huggingface_hub import hf_hub_download, snapshot_download
import pathlib, shutil
repo='ByteDance/LatentSync-1.6'; revision='c42c7e6c8e9c213626389fa7d9a3c444b8536353'
target=pathlib.Path('vendors/LatentSync/checkpoints')
for name in ['latentsync_unet.pt','whisper/tiny.pt','auxiliary/syncnet_v2.model','auxiliary/sfd_face.pth']:
    source=hf_hub_download(repo,name,revision=revision)
    file=target/name;file.parent.mkdir(parents=True,exist_ok=True)
    if not file.exists(): file.symlink_to(source)
snapshot_download('stabilityai/sd-vae-ft-mse', revision='31f26fdeee1355a5c34592e401dd41e45d25a493', ignore_patterns=['*.bin','*.msgpack','*.h5'])
PY
curl -fsSL --retry 2 https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip -o data/buffalo_l-v0.7.zip
echo '80ffe37d8a5940d59a7384c201a2a38d4741f2f3c51eef46ebb28218a7b0ca2f  data/buffalo_l-v0.7.zip' | sha256sum -c -
mkdir -p vendors/LatentSync/checkpoints/auxiliary/models/buffalo_l
unzip -o data/buffalo_l-v0.7.zip det_10g.onnx 2d106det.onnx -d vendors/LatentSync/checkpoints/auxiliary/models/buffalo_l
echo LIPSYNC_RUNTIME_READY
