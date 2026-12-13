#!/usr/bin/env bash
set -euo pipefail
cd /opt/scene-studio
export PATH="$HOME/.local/bin:$PATH"
# Qwen TTS requires Transformers 4.57.3; image/video inference uses 5.20.
# Keep the two runtimes isolated and use a short-lived subprocess per GPU task.
if [ ! -d voice-env ]; then uv venv --python 3.11 voice-env; fi
uv pip install --python voice-env/bin/python --extra-index-url https://download.pytorch.org/whl/cu128 'torch==2.10.0' 'torchaudio==2.10.0' 'qwen-tts==0.1.1' 'numpy<3' 'scipy<2'
if [ ! -d moss-env ]; then uv venv --python 3.11 moss-env; fi
uv pip install --python moss-env/bin/python --extra-index-url https://download.pytorch.org/whl/cu128 'torch==2.10.0' 'torchaudio==2.10.0' 'torchcodec==0.10.0' 'transformers==5.0.0' 'accelerate==1.12.0' soundfile librosa einops scipy
echo VOICE_RUNTIMES_READY
