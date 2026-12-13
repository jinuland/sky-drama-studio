#!/usr/bin/env bash
set -euo pipefail
cd /opt/scene-studio
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv ffmpeg fonts-noto-cjk libgl1 libglib2.0-0
if [ ! -x "$HOME/.local/bin/uv" ]; then curl -LsSf https://astral.sh/uv/install.sh | sh; fi
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.11
if [ ! -d .venv ]; then uv venv --python 3.11 .venv; fi
uv pip install --python .venv/bin/python -r runtime/drama/requirements.txt
# The upstream face helper pins an obsolete torch; preserve the reviewed CUDA stack.
uv pip install --python .venv/bin/python --no-deps facenet-pytorch==2.6.0
uv pip install --python .venv/bin/python ninja==1.13.2 wheel==0.48.0 setuptools==84.2.1
# Qwen's linear-attention convolution otherwise falls back to slow PyTorch ops.
CUDA_HOME=/usr/local/cuda-12.8 MAX_JOBS=4 TORCH_CUDA_ARCH_LIST=8.9 uv pip install --python .venv/bin/python --no-build-isolation --no-deps causal-conv1d==1.7.0
mkdir -p data/models
cache_options=()
if mountpoint -q /opt/dlami/nvme; then
    sudo install -d -o ubuntu -g ubuntu /opt/dlami/nvme/scene-models
    cache_options=(--cache-dir /opt/dlami/nvme/scene-models --ready-marker)
fi
HF_HOME=/opt/scene-studio/data/models .venv/bin/python runtime/drama/cache_models.py --selected --roles planner,portrait,image,video "${cache_options[@]}"
mkdir -p "${SCENE_DATA:-.runtime/drama-data}"
touch "${SCENE_DATA:-.runtime/drama-data}/models.ready"
echo SCENE_MODELS_READY
