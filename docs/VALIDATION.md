# 실제 AWS 배포·생성 검증

2026-12-13, `game-forge` 프로필에서 **새 독립 CloudFormation 스택**을 만들어 검증했습니다. 기존 서비스와 GPU는 연결하거나 변경하지 않았습니다. 이 문서의 실측은 단일 L40S 제작 서버 결과이며 실시간 방송 성능이 아닙니다.

## 환경과 실제 생성 경로

- 리전: 서울 `ap-northeast-2`, EC2 `g6e.4xlarge`, NVIDIA L40S 48GB 한 장
- Ubuntu 22.04 NVIDIA DLAMI, Python 3.11.18, Torch `2.10.0+cu128`, Transformers `5.20.0`, Diffusers `0.42.0.dev0` (고정 커밋은 requirements에 기록)
- 보안 그룹 인바운드 0개, SSM 포트 포워딩으로 실제 서버 UI·API 사용. S3 Public Access Block 전체 활성화
- 기획: Qwen3.8-27B NF4 → 배우: FLUX.2-klein-4B → 장면: Qwen-Image-Edit-2511 → 무대사 영상: Wan2.2-TI2V-5B
- 별도 FastH3 Comfy INT8 런타임은 네이티브 A/V 기술 시험을 수행. 설치 완료 마커만으로 생성 성공을 표시하지 않음

가상 배우 **민서**가 서점에서 오래된 편지를 발견하는 두 컷을 실제 생성했습니다. 다음 값은 한 번의 시험이며 모델 로드·파일 저장·자동 검사·API 폴링을 포함한 작업 시간입니다. 순수 GPU 커널 속도, 예열된 상주 엔진 또는 다른 GPU의 성능으로 해석하지 마세요.

| 단계 | 실제 조건 | 결과 |
|---|---|---|
| 기획 | 한국어, 등장인물 1명, 5초×2컷 | 179.058초, 완료 |
| 배우 | FLUX 768×768, 4스텝 | 76.195초, 완료 |
| 두 컷 이미지 | Qwen Image Edit, 1024×576, 28스텝 | 337.924초, 완료 |
| 두 컷 Wan 영상 | 컷당 1280×704, 121프레임, 24fps, 32스텝 | 총 988.614초, 완료 |
| MP4 편집·내보내기 | 5초+5초, H.264/AAC, 864×480, 24fps | 3.840초, 실제 10.000초 파일 |
| 브라우저 재생 | AWS에서 SSM 터널을 거쳐 미디어 제공 | readyState 4, 재생 시간 증가, 오류 없음 |
| 첫 배우 음성 참조 | Qwen3-TTS-12Hz-1.7B-VoiceDesign, 4초 | 661.88초, 첫 가중치 읽기·로딩 포함 |
| FastH3 네이티브 A/V smoke | 512×288, 124프레임, 24fps, 참조 사진 1장 | 132.194초, 실제 컨테이너 5.175초 |

[Wan 무대사 완성본 MP4](media/minseo-wan-silent.mp4)는 전체 FFmpeg 디코딩을 통과했습니다. 의도적으로 무대사인 예제이며, 최종 내보내기의 AAC 트랙은 무음입니다. 이를 음성 생성 성공의 증거로 사용하지 않습니다.

FastH3 smoke는 **실제 생성 원본**에 영상·음성 트랙이 있고 전체 디코딩과 비무음 RMS(0.17895)를 통과했습니다. Whisper-large-v3-turbo 전사는 요청한 “안녕하세요. 오늘의 이야기를 시작할게요.”와 정규화 CER 0으로 일치했습니다. 이 시험에는 배우 목소리 복제 참조를 넣지 않았습니다.

## 대사 편집 → 네이티브 A/V → 최종 MP4

같은 배우·키프레임을 유지하고 장면 대사를 `민서: 다시 시작할게.` / `민서: 내 이야기를 써야지.`로 편집했습니다. 비발화 동작 지시도 대사와 맞춰 수정했습니다. Qwen TTS로 만든 목소리·대사 참조를 FastH3에 넣고 **생성된 원본 음성을 유지**했습니다. 생성 후 음성을 TTS 트랙으로 교체하지 않았습니다.

[대사가 있는 실제 완성본 MP4](media/minseo-native-av.mp4): 864×480, 24fps, 영상 10.000초 / 컨테이너 10.001초, H.264/AAC, 한국어 자막 포함. 전체 FFmpeg 디코딩을 통과했습니다. 최종 내보낸 AAC를 다시 전사한 결과는 “다시 시작할게 내 이야기를 써야지”로 정규화 CER 0이었고, 두 발화는 각각 0~3.40초와 5.46~7.70초에 있어 편집 경계에서 잘리지 않았습니다. 두 5초 구간의 음성 RMS도 0.08531 / 0.16320으로 비무음입니다.

| 단계 | 실제 결과 |
|---|---|
| 첫 대사 복제 | 2.16초 음성, 552.52초 (첫 가중치 읽기·로딩 포함) |
| FastH3 첫 컷 렌더 작업자 | 167.891초, 864×480 / 124프레임 / 8스텝 |
| FastH3 둘째 컷 렌더 작업자 | 199.187초, 같은 출력 크기·프레임·스텝 |
| 첫 컷 API 전체 작업 | 1507.066초 (첫 음성 설계·복제·검사 포함) |
| 둘째 컷 API 전체 작업 | 276.300초 (다른 대사·장면, 음성 복제 10.29초 포함) |
| 두 컷 최종 편집·내보내기 | 4.376초 |

모델은 INT8 ConvRot diffusion/text encoder, FP16 영상 VAE, FP32 음성 VAE, **native dense attention**입니다. FastVideo VSA 또는 B300 멀티 GPU 실측과 섞지 않습니다. 작업별 새 추론 프로세스를 쓰며 OS 캐시와 입력 조건이 다릅니다. 첫 컷과 둘째 컷은 같은 입력 반복 벤치마크가 아닙니다.

각 네이티브 컷의 원본 음성도 전체 전사 CER 0이었습니다. 최종 영상의 모든 1초 대표 프레임에서 표정 변화·발화 입 움직임·편지를 드는 동작과 5초 지점 컷 전환을 직접 살폈습니다. **첫 컷은 얼굴 검사 124프레임 중 1프레임이 기준 0.62 아래(0.616661)여서 `review`**, 둘째 컷은 `matched`입니다. 음성 자연스러움과 립싱크를 최종 승인하지 않았습니다.

음성 준비 중 SSM HTTP 조회 연결이 한 번 끊겼지만 서버 프로세스와 생성 작업은 유지됐습니다. 같은 작업을 조회해 이어갔고 GPU 작업을 중복 제출하지 않았습니다. 검증 CLI는 이제 조회 GET만 제한적으로 재시도하며, 중복 생성 위험이 있는 POST는 자동 재전송하지 않습니다.

## 실패·수정과 품질 범위

- Qwen3.5-4B는 첫 기획에서 영어 제목, 두 번째에서 경고 문구 과다 출력과 JSON 미완성으로 실패했습니다. 실패를 성공으로 세지 않았습니다. 권장 baseline을 실제 성공한 27B NF4로 바꿨습니다.
- 한국어 표기 교정은 같은 모델로 지정 필드를 **한 번만** 보완하고 원문·변경 내용을 감사 기록에 남깁니다. 엄격한 검증을 우회하지 않습니다. 생성 운영 메타데이터인 경고 배열만 제한하며 사용자 시나리오·대사는 잘라내지 않습니다.
- 최초 CUDA 13 FastH3 경로는 Qwen3VL의 `cublasLtMatmulAlgoGetHeuristic`에서 `CUBLAS_STATUS_NOT_INITIALIZED`로 실패했습니다. 별도 CUDA 12.8 환경에서 실제 A/V 생성을 통과했습니다. allocator 환경도 정리했으므로 CUDA 버전 하나만을 원인으로 확정하지 않습니다.
- 실제 배포에서 발견한 S3 서명 URL의 리전 처리, API 시작 대기, 한국어 폰트, 음성 모델 캐시·SoX 의존성, 빈 선택 음성 필드 기본값을 설치 코드에 반영했습니다. GPU 자식 프로세스들은 같은 호스트 잠금을 사용합니다.
- Wan의 전체 디코딩 프레임 얼굴 유사도 검사와 대표 프레임 직접 검토를 수행했습니다. 시선·눈 깜박임·편지를 드는 동작은 보였으나, 배경·소품의 완전한 연속성과 모든 손동작을 승인한 것은 아닙니다.
- ASR·얼굴 점수·정지 프레임으로 **음성 자연스러움, 배우 목소리 일치, 립싱크** 통과를 단정하지 않습니다. 기술 시험의 `acceptReview`는 품질 승인과 다릅니다.
- Bedrock, Fish, base H3, Kandinsky, MOSS, Singularity, 다중 화자 및 다른 인스턴스는 이번 수명주기 시험에서 검증하지 않았습니다. 백업 파일 검사와 빈 새 서버로의 실제 복원 시험도 구분합니다.

## 백업·전체 삭제 확인

백업을 로컬에 내려받아 압축 해제했고 SQLite `integrity_check=ok`, MP4 6개 보존, 두 완성본의 SHA256 일치를 확인했습니다. 원본 영상·음성·프로젝트·오류 로그는 비공개 로컬 백업에 유지했습니다. 계정 해시도 들어 있으므로 백업 전체를 GitHub에 올리지 않았습니다. 빈 새 AWS 서버로의 복원 시험은 수행하지 않았습니다.

테스트 종료 후 정확히 이번 스택만 `destroy --purge-data --confirm-stack`으로 삭제했습니다. 별도 AWS 조회 10개로 EC2 `terminated`, 루트 EBS·ENI·보안 그룹 없음, S3 버킷 없음, IAM 역할 2개·인스턴스 프로필 없음, Scheduler 없음, CloudFormation 스택 없음을 확인했습니다. 빌려 사용한 기존 VPC·서브넷은 그대로이며 기존 라이브/GPU 서비스는 변경하지 않았습니다. 독립 정지 기한을 연장하지 않았으며, 기한 전에 모든 시험을 끝내고 서버 종료를 요청했습니다. 일반 OS 종료 대기가 길어 백업 검사 후 AWS 공식 `Force + SkipOsShutdown`을 요청했고, 기존 삭제 명령이 실제 종료 후 나머지 정리를 이어갔습니다. 강제 요청 수락 자체를 삭제 완료로 세지 않았습니다.

실측 파라미터·MP4 해시·백업 검사·삭제 응답은 [검증 결과 JSON](validation/aws-2026-12-13.json)에 있습니다. 리소스 식별자와 자격 증명은 공개 기록에서 제외했습니다.

![실제 AWS 완성본 검토 및 다운로드 화면](media/export.png)

## CPU·UI 회귀 검사

| 검사 | 결과 |
|---|---|
| Python API·권한·계정·큐·장면·대사·편집·기획 교정 | 175개 통과 |
| Node.js UI 상태·프로젝트·작업·리뷰 흐름 | 40개 통과 |
| Python compileall / 셸 문법 / JSON 문법 | 통과 |
| cfn-lint 및 AWS CloudFormation ValidateTemplate | 통과 |

CPU 유닛 테스트의 모델 호출은 stub/mock입니다. 위 실제 AWS GPU 결과와 별개입니다.

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/drama-ui.test.mjs
.venv/bin/python -m compileall -q runtime scripts
for script in scripts/*.sh runtime/drama/*.sh; do bash -n "$script"; done
.venv/bin/python -m json.tool infra/stack.json >/dev/null
~~~

FFmpeg/FFprobe가 필요합니다 (Ubuntu: `sudo apt-get install ffmpeg`, macOS: `brew install ffmpeg`). AWS 생성 검증은 [배포 문서](DEPLOYMENT.md#실제-작업-검증-명령)의 `scripts/validate-api.py`로 재현합니다. 생성 뒤에는 백업하고 반드시 `destroy`까지 실행하세요.
