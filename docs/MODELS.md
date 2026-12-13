# 모델·GPU 설치와 생성 검증

CPU 설치와 GPU 준비는 별개입니다. 기본 AWS 서버는 NVIDIA L40S 48GB급 `g6e.4xlarge`이며, **실제 AWS 배포와 GPU 추론 결과는 [검증 기록](VALIDATION.md)에 있습니다.** 아래는 모델별 설치 레시피입니다. 다운로드 권한·메모리·CUDA·패키지 호환을 실제 서버에서 확인하세요.

## 모델 경로

| 용도 | 포함된 경로 | 구분 |
|---|---|---|
| 기획 | Qwen 계열, 선택적 Bedrock Converse | 한국어 이야기·장면 JSON |
| 배우 초상 | FLUX 계열 | 고정 인물 참조 |
| 장면 이미지 | Qwen Image Edit 계열 | 배우·배경·구도 참조 |
| 기본 이미지→영상 | Wan2.2 TI2V 5B | 짧은 무대사 영상부터 검사 |
| 네이티브 영상·음성 | H3 / FastH3 Comfy INT8 | 별도 런타임·체크포인트 필요 |
| 음성 | Qwen TTS, Fish 선택 경로 | 목소리 참조·복제·평가 |
| 후보·연구 | Kandinsky, MOSS, AnyID, 업스케일, Singularity 등 | 런타임별 준비 필요, 기본 보장 아님 |

정확한 모델 ID·revision은 `models.json`, `candidates.json`, `fasth3.json`을 확인하세요. 코드와 가중치 라이선스는 다릅니다. 원래 프로젝트의 고급 선택은 `selection.json`에 보존했으며, **처음 배포한 서버에서 전부 설치된 것으로 간주하지 않습니다. 4B 기획 모델은 별도 실험 경로이며 권장 baseline은 27B NF4를 사용합니다.** 첫 설치는 아래 baseline을 권장합니다.

## 1. 서버 셸 접속

[배포 문서](DEPLOYMENT.md)의 4단계까지 수행하고 로컬에서 다음을 실행합니다.

~~~bash
export STUDIO_INSTANCE=$(aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
  cloudformation describe-stacks --stack-name "$STUDIO_STACK" \
  --query 'Stacks[0].Outputs[?OutputKey==`InstanceId`].OutputValue' --output text)
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ssm start-session --target "$STUDIO_INSTANCE"
~~~

SSM 서버 터미널에서:

~~~bash
sudo systemctl stop scene-studio
sudo -iu ubuntu
cd /opt/scene-studio
nvidia-smi
ls /usr/local/cuda-12.8
export SCENE_DATA=/opt/scene-studio/.runtime/drama-data
~~~

CUDA/드라이버가 없거나 GPU가 확인되지 않으면 설치를 계속하지 말고 이미지 선택을 확인하세요. 다운로드와 컴파일이 길어질 수 있으며, **독립 정지 기한은 설치 중에도 유지**됩니다. 임시 NVMe가 없는 서버도 EBS에 설치할 수 있지만 공간·속도가 다릅니다.

## 2. baseline 설치

~~~bash
.venv/bin/python scripts/model-profile.py baseline
bash runtime/drama/bootstrap.sh
bash runtime/drama/bootstrap_voice.sh
sudo systemctl restart scene-studio
~~~

기획 Qwen3.8-27B(NF4), 초상 FLUX.2-klein-4B, 이미지 Qwen-Image-Edit-2511, 영상 Wan2.2-TI2V-5B, Qwen 음성을 선택합니다. **Wan으로 구성했음을 명시하는 선택**이며 FastH3를 요청했는데 몰래 Wan으로 대신 생성하는 기능은 없습니다. 5초 이하의 무대사 컷부터 테스트하세요. 기본 `requirements.txt`는 CPU API용이고, `runtime/drama/requirements.txt`는 별도 GPU용입니다.

Qwen 음성 런타임은 `voice-env`에 격리됩니다. 설치 스크립트가 고정 음성 설계·복제 가중치와 ASR·화자 비교 모델도 함께 내려받습니다. 참조 사진·음성 업로드는 사용 권한이 있는 가상/자체 배우 자료로 합니다.

## 3. FastH3 추가 설치와 실제 A/V 시험

baseline 설치 후 같은 서버에서 (L40S 실측 통과 환경은 Torch 2.10 + CUDA 12.8입니다):

~~~bash
cd /opt/scene-studio
sudo install -d -o ubuntu -g ubuntu /opt/dlami/nvme/scene-fasth3
.venv/bin/python runtime/drama/bootstrap_fasth3.py
# 본인 이미지 파일을 서버의 /opt/scene-studio/reference.png 에 먼저 준비합니다.
.venv/bin/python scripts/smoke-fasth3.py --image /opt/scene-studio/reference.png
sudo systemctl restart scene-studio
~~~

`bootstrap_fasth3.py`의 기본 PyTorch 휠은 CUDA 12.8입니다. `SCENE_FASTH3_CUDA=cu130`은 별도 실험 선택이며, 이번 L40S 시험에서는 CUDA 13 경로가 Qwen3VL의 cuBLASLt 초기화 단계에서 실패했습니다. 재설치·시험 시작 시 오래된 기술 준비 마커를 지웁니다.

`bootstrap_fasth3.py`는 고정 revision과 파일 SHA256을 검증하지만 **추론은 하지 않습니다.** `smoke-fasth3.py`는 512×288·124프레임의 짧은 네이티브 A/V를 실제 생성하고 FFprobe의 영상·음성 트랙, 전체 디코딩, 모델 revision과 실효 음성 RMS를 확인한 경우에만 `fasth3-tested.json`을 기록합니다. 모델이 스스로 말하는 시험이며 배우 목소리 복제 정확도를 검증하는 시험은 아닙니다.

생성된 `.runtime/smoke-fasth3/trial.mp4`를 직접 재생해서 무음·대사 누락·화자·얼굴·입 모양을 확인하세요. readiness는 **기술적 실행 가능**, 품질 검수는 별도 pending입니다. 이후 UI의 영상 경로에서 **FastH3**를 명시적으로 선택합니다. `auto`는 준비 상태와 장면에 따라 경로를 정하므로 실제 작업의 모델 기록을 확인하세요.

모델 캐시는 `/opt/dlami/nvme/scene-fasth3`에 있습니다. 이 경로가 instance-store이면 정지·시작 때 사라집니다. 재설치 후 실제 시험을 다시 수행하세요. 마커를 수동으로 `ready:true`로 만들지 마세요.

## 4. 고급 원본 레시피

`model-profile.py original`은 기존 선택인 planner38/image21/minimax_h3/fish_s2로 되돌립니다. **설치 명령이 아닙니다.** 전체 H3 BF16 가중치 다운로드와 네이티브 Comfy용 `/opt/dlami/nvme/scene-h3-base/verified.json`은 서로 다른 준비입니다. 이 저장소에는 base-H3 Comfy 패키지를 처음부터 자동 생성하는 설치기가 없으므로 기본 지원으로 보지 마세요. FastH3 설치로 base H3가 준비되었다고 표시하지 않습니다.

Fish가 필요한 경우 `sudo bash runtime/drama/bootstrap_fish.sh`로 별도 런타임을 준비할 수 있습니다. 모델별 연구/상업 이용 조건을 먼저 확인하세요. AnyID, lipsync, Singularity 등은 연구용 어댑터이며 기본 배포 검사에 포함하지 않습니다.

Bedrock 기획은 기본 IAM에서 비활성입니다. 자신의 리전에서 실제 호출 가능한 모델 ID를 `bedrock_planner.py`에서 확인/설정하고, 전용 EC2 역할에 필요한 모델의 `bedrock:InvokeModel` 권한만 추가한 뒤 실제 Converse 결과를 검증하세요. 검증 전 `bedrock-planners-ready.json`을 작성하지 마세요. 모델 명칭 목록은 해당 계정의 이용 가능성을 보장하지 않습니다.

## 5. 최소 수용 검사

1. UI에서 짧은 이야기 기획. 원문 사건·배우·대사가 임의로 빠지지 않는지 확인.
2. 배우 초상 후보 선택, 기준 이미지 확정. 여러 배우의 대사는 `배우 이름: 대사`로 구분.
3. 한 장면 키프레임 생성 후 얼굴·손·배경·구도를 직접 검토.
4. 5초 이하 무대사 영상 생성 → 1명 대사 A/V → 다중 화자 순서로 검사.
5. 대사 전사, 음성의 무음/잘림/반복, 화자 일치, 입 모양, 카메라·인물 연속성 확인.
6. 두 컷을 편집·자막·내보내기하고 MP4의 A/V 및 전체 디코딩 확인.
7. 작업을 대기 상태에서 재시작해 큐와 미디어·로그가 보존되는지 확인.

성공한 모델·revision·GPU·해상도·프레임·참조 수·예열 여부·각 단계 시간을 함께 기록하세요. 한 서버/레시피의 시간을 다른 모델·다중 GPU·다른 해상도 성능으로 일반화하지 마세요.
