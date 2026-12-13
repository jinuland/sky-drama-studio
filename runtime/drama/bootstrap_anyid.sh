#!/usr/bin/env bash
set -euo pipefail
cd /opt/scene-studio
mkdir -p vendors /opt/dlami/nvme/scene-models
if [ ! -d vendors/AnyID/.git ]; then git clone https://github.com/JoHnneyWang/AnyID.git vendors/AnyID; fi
git -C vendors/AnyID checkout 239fa15a401ff4f1abcbd90ead4a57d5505e87e2
chown -R ubuntu:ubuntu vendors/AnyID
sudo -u ubuntu /home/ubuntu/.local/bin/uv venv --python .venv/bin/python --allow-existing anyid-env
# Share the large, reviewed CUDA installation. Private package versions take
# precedence over this appended path and do not change the serving environment.
echo '/opt/scene-studio/.venv/lib/python3.11/site-packages' > anyid-env/lib/python3.11/site-packages/scene_cuda.pth
sudo -u ubuntu /home/ubuntu/.local/bin/uv pip install --python anyid-env/bin/python --no-deps \
  transformers==4.49.0 tokenizers==0.21.4 huggingface-hub==0.36.0 \
  diffusers==0.32.2 peft==0.15.2 easydict==1.13 decord==0.6.0 \
  opencv-python-headless==4.11.0.86 numpy==1.26.4
sudo -u ubuntu .venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
for repo,revision,patterns in [
    ('JonneyWang/AnyID','d516b069c7ba6cfd487cfa432a4d44509b020fa2',['*.json','*.safetensors']),
    ('Wan-AI/Wan2.2-TI2V-5B','921dbaf3f1674a56f47e83fb80a34bac8a8f203e',['*.json','*.safetensors','*.pth','google/**'])]:
    snapshot_download(repo,revision=revision,allow_patterns=patterns,cache_dir='/opt/dlami/nvme/scene-models',max_workers=2)
    print('ANYID_MODEL_CACHED',repo,flush=True)
PY
echo ANYID_RUNTIME_PREPARED
