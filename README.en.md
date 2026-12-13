# SCENE · AI drama studio on AWS

**From a story idea to a short film:** plan characters and shots, select actor portraits and voice references, generate keyframes and video, compare takes, edit and export MP4.

[한국어 기본 문서](README.md) · [Deployment and deletion](docs/DEPLOYMENT.en.md) · [Model setup](docs/MODELS.md) · [Validation](docs/VALIDATION.md)

![Actual standalone UI, before model installation](docs/media/studio.png)

This screenshot shows the locally running UI. It is not evidence of GPU generation. The application is an asynchronous production studio, separate from the live-shopping service. A one-minute film is assembled from multiple shots; live B300 benchmark latency does not apply here.

## Production workflow

1. Enter a story, genre, target duration and aspect ratio.
2. Review the generated plan; select character portraits and voice references.
3. Edit shot framing, camera motion and dialogue; generate keyframes and video candidates.
4. Compare takes and continuity. Review faces, spoken words, speaker identity, lips and audio manually.
5. Edit shot order, length and subtitles; assemble and export the finished MP4. Continue projects as series episodes.

Nonhuman characters need visual review. Face similarity and speech recognition alone cannot establish good lip sync or natural performance. Explicitly name dialogue speakers when multiple characters are visible.

## Architecture

![AWS architecture](docs/architecture/studio.en.png)

The provided AWS stack uses one GPU EC2 instance for FastAPI, a SQLite WAL job queue, project files and serialized GPU inference. S3 stores private artifacts. Access the application through an SSM port-forwarding session: the security group has **no inbound ports**. Password accounts and ownership checks run on the server.

An independent EventBridge Scheduler stops the instance at a fixed deadline, two hours by default. Stopped EBS/S3 resources still incur charges. Use `destroy` for full resource removal. The orange diagram lane—Step Functions, MediaConvert and CloudFront—is an extension design, not part of this deployment.

## Local UI

~~~bash
git clone https://github.com/jinuland/sky-drama-studio.git
cd sky-drama-studio
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scripts.account director
SCENE_ACCESS_MODE=account .venv/bin/python -m uvicorn runtime.drama.app:app \
  --host 127.0.0.1 --port 8088
~~~

Open [localhost:8088](http://127.0.0.1:8088), then log in. This installs only CPU API dependencies; generation requires a separate NVIDIA GPU/model installation. Missing model readiness returns 503 rather than pretending to generate a film.

## Deploy, operate, remove

Follow [DEPLOYMENT.en.md](docs/DEPLOYMENT.en.md) for account verification, infrastructure creation, source deployment, login, SSM connection, backup, stop/start and irreversible deletion. The template targets an Ubuntu NVIDIA DLAMI on `g6e.4xlarge` with L40S 48GB. GPU setup instructions are in [MODELS.md](docs/MODELS.md); the portable first-install baseline explicitly selects Wan2.2 for short silent clips. The original H3/FastH3 and voice adapters remain available as separate recipes, not preinstalled services or silent fallbacks.

Kling/Seedance provider adapters, distributed job orchestration, public HTTPS serving and MediaConvert delivery are possible extensions, **not implemented integrations**. See [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Validation and limitations

Local checks passed: **171 CPU tests and 40 UI tests**, Python compilation, shell/JSON syntax and a real browser UI load. This extraction has not yet completed a fresh AWS create→GPU generation→backup→destroy trial. No new GPU was launched, no new inference timings were measured, and existing production services were left unchanged. CI covers CPU behavior, not GPU quality or performance.

Code is [MIT](LICENSE). Model weights, third-party runtimes and AWS icons retain their respective licenses. Some voice models have research/community restrictions; verify commercial rights separately. User projects, credentials, private media and model weights are excluded.
