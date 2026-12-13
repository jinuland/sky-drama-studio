# 독립 저장소 검증 범위

2026-12-13 로컬 검사입니다. 운영 중인 기존 AWS 서비스는 변경하지 않았습니다.

| 검사 | 결과 |
|---|---|
| Python CPU API·권한·계정·큐·장면·대사·편집 | 171개 통과 |
| Node.js UI 상태·프로젝트·작업·리뷰 흐름 | 40개 통과 |
| Python compileall / 셸 문법 / JSON 문법 | 통과 |
| cfn-lint AWS 리소스 스키마 검사 | 통과 |
| AWS CloudFormation ValidateTemplate (리소스 생성 없음) | 통과 |
| 실제 브라우저에서 독립판 UI 로드 | 통과, README 스크린샷 |
| 새 AWS 계정 create→deploy→GPU 생성→backup→destroy | 미실행 |
| GPU 패키지 설치 / A/V 생성 / 처리 시간·품질 | 이번 분리본에서 미측정 |

분리 과정에서 쇼핑·댄스 라우트와 UI 링크를 제거했습니다. 음성 복제는 화면에 보이는 첫 인물을 고르는 대신 명시된 대사 화자를 사용합니다. 두 명 이상일 때 익명 대사를 임의로 배정하지 않습니다. 단일 화자 복제 테스트에도 명시적 이름을 부여했습니다. 테스트 계정 비밀번호는 fixture이며 실 계정 자료를 포함하지 않습니다.

기존 silent-H3 지원과 일치하도록 검토 게이트 테스트를 수정했고, FastH3 준비 이후에도 화자가 모호한 대사를 거절하는 검사를 추가했습니다. 새 모델 생성 성공을 시뮬레이션한 것으로 보지 마세요. 모델을 호출하는 유닛 테스트는 CPU stub/mock을 사용합니다.

재현 전 FFmpeg/FFprobe를 설치하세요 (Ubuntu: `sudo apt-get install ffmpeg`, macOS: `brew install ffmpeg`). 미디어 합성·디코딩 검사는 CPU에서도 FFmpeg가 필요합니다.

재현:

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/drama-ui.test.mjs
.venv/bin/python -m compileall -q runtime scripts
for script in scripts/*.sh runtime/drama/*.sh; do bash -n "$script"; done
.venv/bin/python -m json.tool infra/stack.json >/dev/null
~~~

AWS 템플릿의 스키마/정책 검증과 실제 전체 수명주기 시험은 별개입니다. 배포 전 AMI·CUDA·쿼터·패키지 및 모델 접근 권한을 확인하고 [설치 수용 검사](MODELS.md#5-최소-수용-검사)를 수행하세요. 미확인 항목을 통과로 표시하지 않습니다.
