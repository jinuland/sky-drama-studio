#!/usr/bin/env bash
# Run through SSM as root on a fresh Ubuntu NVIDIA DLAMI.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3-venv git ffmpeg fonts-noto-cjk libgl1 libglib2.0-0 curl
install -d -o ubuntu -g ubuntu /opt/scene-studio
cd /opt/scene-studio
sudo -u ubuntu -H bash -euo pipefail -c 'curl -fLsS https://astral.sh/uv/install.sh | sh; "$HOME/.local/bin/uv" python install 3.11; if [ ! -x .venv/bin/python ]; then "$HOME/.local/bin/uv" venv --python 3.11 .venv; fi; "$HOME/.local/bin/uv" pip install --python .venv/bin/python -r requirements.txt'
cat > /etc/scene-studio.env <<ENV
SCENE_ACCESS_MODE=account
SCENE_DATA=/opt/scene-studio/.runtime/drama-data
HF_HOME=/opt/scene-studio/data/models
SCENE_BUCKET=${STUDIO_BUCKET:?}
AWS_DEFAULT_REGION=${STUDIO_REGION:?}
ENV
chmod 600 /etc/scene-studio.env
cat > /etc/systemd/system/scene-studio.service <<UNIT
[Unit]
Description=SCENE drama studio
After=network-online.target
[Service]
User=ubuntu
WorkingDirectory=/opt/scene-studio
EnvironmentFile=/etc/scene-studio.env
ExecStart=/opt/scene-studio/.venv/bin/python -m uvicorn runtime.drama.app:app --host 127.0.0.1 --port 8088
Restart=on-failure
RestartSec=5
UMask=0077
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now scene-studio
for attempt in $(seq 1 60); do
  if curl --fail --silent http://127.0.0.1:8088/login > /dev/null; then
    echo SCENE_API_READY
    exit 0
  fi
  sleep 1
done
journalctl -u scene-studio --no-pager -n 30
exit 1
