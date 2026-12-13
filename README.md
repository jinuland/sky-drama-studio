# SCENE · AWS AI 드라마 스튜디오

**한 줄의 이야기에서 배우·목소리·장면·편집까지.** 같은 인물의 참조 이미지를 이어 쓰고, 컷마다 대사와 연출을 고쳐 짧은 드라마를 만드는 독립 제작 도구입니다.

[English](README.en.md) · [AWS 배포·전체 삭제](docs/DEPLOYMENT.md) · [모델 설치](docs/MODELS.md) · [검증 범위](docs/VALIDATION.md)

![독립판 드라마 스튜디오 실제 UI](docs/media/studio.png)

*실제 AWS L40S 서버에서 기획·배우·두 컷 이미지 생성 후 촬영한 제작 화면입니다. 영상 출력과 시험 범위는 [검증 기록](docs/VALIDATION.md)에 별도로 기록합니다.*

[대사 있는 실제 MP4](docs/media/minseo-native-av.mp4) · [Wan 무대사 MP4](docs/media/minseo-wan-silent.mp4) · [검증·삭제 결과 JSON](docs/validation/aws-2026-12-13.json)

## 무엇을 만들 수 있나요?

1. **시나리오 구성** — 이야기, 장르, 목표 길이와 화면 비율을 정하고 배우·장면·대사를 기획합니다.
2. **배우와 목소리 확정** — 인물별 기준 이미지와 음성 참조를 만들고 후보를 선택합니다. 비인간 캐릭터도 별도 검토합니다.
3. **컷 제작** — 키프레임·카메라·동작·대사를 장면별로 수정하고, 이미지·영상 후보 및 이전 테이크를 비교합니다.
4. **연속성과 검수** — 인물·화자·대사·장면 연결을 확인합니다. 얼굴 점수나 ASR만으로 립싱크·자연스러움 통과를 선언하지 않습니다.
5. **완성본 내보내기** — 컷 길이·순서·자막을 편집하고 MP4를 합칩니다. 시리즈 설정과 다음 에피소드를 이어갈 수 있습니다.

쇼핑 방송과 별개의 **비동기 제작 도구**입니다. 1분짜리 완성본은 여러 컷을 이어 만듭니다. 실시간 방송의 B300 처리 속도나 무중단 재생 성능을 이 저장소에 적용하지 않습니다.

## 아키텍처

![AWS 아이콘 기반 제작 아키텍처](docs/architecture/studio.ko.png)

기본 배포는 **EC2 한 대**에 FastAPI, SQLite 작업 큐, 파일, GPU 작업자를 함께 둡니다. 모델을 작업별로 로드하고 GPU 사용을 직렬화합니다. S3는 비공개 아티팩트 보관소입니다. 브라우저는 SSM 포트 포워딩으로 접속하므로 인바운드 포트를 열지 않습니다.

독립 EventBridge Scheduler가 지정 시각에 EC2를 **정지**합니다. 기본 2시간이며 생성·시작 명령에서 1~24시간을 명시할 수 있습니다. 정지는 디스크·S3 삭제가 아닙니다. **비용을 완전히 정리하려면 `destroy`를 실행하세요.**

아래 주황색 경로는 확장 설계입니다. Step Functions 제작 파이프라인, MediaConvert 납품 인코딩, CloudFront 완성본 배포는 현재 템플릿에 포함되지 않습니다. [확장과 운영 범위](docs/ARCHITECTURE.md)를 참고하세요.

## 5분 로컬 UI 시작

Python 3.11+, Node.js 22+는 UI 검사에 사용합니다. FFmpeg·NVIDIA GPU·별도 모델 설치는 실제 생성 시 필요합니다.

~~~bash
git clone https://github.com/jinuland/sky-drama-studio.git
cd sky-drama-studio
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scripts.account director
SCENE_ACCESS_MODE=account .venv/bin/python -m uvicorn runtime.drama.app:app \
  --host 127.0.0.1 --port 8088
~~~

[http://127.0.0.1:8088](http://127.0.0.1:8088)에서 방금 만든 계정으로 로그인합니다. 다른 터미널에서 실행하세요. 예제 이야기는 [examples/story.ko.txt](examples/story.ko.txt)에 있습니다. **이 단계는 UI/API만 설치하며 GPU·가중치를 설치하지 않습니다.** 준비되지 않은 생성 요청은 503으로 거절합니다.

## AWS 배포 순서

[배포 문서](docs/DEPLOYMENT.md)에 아래 모든 단계의 복사 가능한 명령과 실패 시 정리가 있습니다.

1. AWS CLI·Session Manager 플러그인·프로필·계정 확인
2. 같은 리전의 VPC, 인터넷 연결 서브넷, Ubuntu NVIDIA DLAMI 선택
3. CloudFormation으로 전용 GPU 서버·비공개 S3·IAM·SSM·정지 예약 생성
4. 소스 배포 → 운영 계정 생성 → SSM 터널 접속
5. 모델 레시피 선택·설치 → 짧은 생성·음성·편집 출력 검수
6. 백업 → 정지 또는 **전체 삭제** → 잔여 리소스 확인

가장 먼저 시도할 레시피는 [baseline](docs/MODELS.md)입니다. 원래 도구의 H3/FastH3·다중 음성 실험 경로도 포함하지만 **별도의 런타임과 실제 시험이 필요합니다.** 설치 파일은 준비 완료 증명이 아닙니다. 다른 모델로 몰래 대체하지 않습니다.

## 소스 구성

| 경로 | 역할 |
|---|---|
| `public/drama/` | 한국어 제작 UI, 로그인, 비교·검토 화면 |
| `runtime/drama/` | FastAPI, SQLite, 작업 큐, 이미지·영상·음성 처리 |
| `runtime/drama/skills/` | 이야기·샷·연출 프롬프트 계약 |
| `scripts/aws.py` | 계정 확인, 배포, 접속, 계정 관리, 백업·정지·삭제 |
| `infra/stack.json` | 전용 AWS 리소스와 독립 정지 예약 |
| `tests/` | CPU API·권한·대사·큐·편집·UI 검사 |

## 검증과 제한

CPU 테스트 **175개**, UI 테스트 **40개**를 통과했습니다. `game-forge`의 새 서울 L40S 서버에서 실제 배포 → 기획·배우·이미지·영상 생성 → 대사 포함 10초 MP4 내보내기 → 브라우저 끝까지 재생 → 백업 → **전체 테스트 스택 삭제**를 검증했습니다. 최종 MP4의 두 대사는 전사 CER 0입니다. 첫 FastH3 컷의 얼굴 1프레임은 `review`이며 립싱크·자연스러움 최종 승인과는 구분합니다. [실측·실패·삭제 기록](docs/VALIDATION.md)을 확인하세요.

기본 인프라는 L40S 48GB급 `g6e.4xlarge` 한 대를 대상으로 합니다. 모델·해상도·참조 수에 따라 메모리 부족 또는 긴 대기가 생길 수 있습니다. 자동 확장·팀 협업 충돌 해결·공개 인터넷 서비스·고가용성 구성은 제공하지 않습니다. AWS 가격은 리전과 시간에 따라 달라지므로 배포 전 자신의 계정에서 확인하세요.

## 라이선스

코드는 [MIT](LICENSE)입니다. 모델·런타임·AWS 아이콘은 각각의 라이선스를 따릅니다. Fish 등 일부 음성 모델은 연구/커뮤니티 조건이므로 상업 이용 권한을 별도 확인하세요. 배우 참조 사진·음성·음악은 사용할 권한이 있는 자료로 준비하고 완성본을 직접 검수하세요. 개인 프로젝트, 로그인 정보, 원본 모델 가중치는 포함하지 않습니다.
