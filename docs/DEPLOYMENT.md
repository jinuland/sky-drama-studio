# 배포부터 전체 삭제까지

이 문서는 새 계정의 독립 스튜디오 한 대를 대상으로 합니다. 기존 라이브·쇼핑·드라마 서비스에 연결하지 않습니다. GPU 생성·스토리지는 유료입니다. 실제 독립 AWS 시험 범위와 결과는 [검증 기록](VALIDATION.md)을 참고하세요.

## 1. 준비

Python 3.11+, Git, AWS CLI v2, [Session Manager 플러그인](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)이 필요합니다. CloudFormation·EC2·IAM·S3·Scheduler·SSM을 관리할 수 있는 배포 계정과 G/VT 계열 On-Demand vCPU 쿼터가 필요합니다. `g6e.4xlarge`는 16 vCPU입니다. 프로필에는 본인 자격 증명을 설정하며 저장소에는 넣지 않습니다.

~~~bash
git clone https://github.com/jinuland/sky-drama-studio.git
cd sky-drama-studio
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
aws configure sso --profile YOUR_PROFILE
aws sso login --profile YOUR_PROFILE
~~~

일반 access key 프로필을 이미 설정했다면 SSO 명령은 생략합니다. 이후 같은 터미널에서 다음을 설정합니다.

~~~bash
export STUDIO_PROFILE=YOUR_PROFILE
export STUDIO_REGION=ap-northeast-2
export STUDIO_ACCOUNT=YOUR_12_DIGIT_ACCOUNT_ID
export STUDIO_STACK=my-drama-studio
aws --profile "$STUDIO_PROFILE" sts get-caller-identity --query Account --output text
~~~

출력과 `STUDIO_ACCOUNT`가 같아야 합니다. 모든 `scripts/aws.py` 명령은 STS 확인 후 작업하며 다르면 중단합니다. 아래 함수를 유지하면 인자를 누락하지 않습니다.

~~~bash
studio() {
  .venv/bin/python scripts/aws.py "$@" \
    --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
    --account-id "$STUDIO_ACCOUNT" --stack "$STUDIO_STACK"
}
~~~

## 2. 리소스 선택

EC2 콘솔에서 같은 리전의 **Ubuntu 22.04/24.04 NVIDIA GPU DLAMI x86_64**를 선택합니다. NVIDIA 드라이버, `/usr/local/cuda-12.8`, SSM Agent, `ubuntu` 사용자를 확인하세요. ARM/CPU 이미지나 임의 Marketplace 이미지를 사용하지 마세요. AMI 이용약관 동의가 필요할 수 있습니다.

VPC와 서브넷은 계정에서 선택합니다. 이 템플릿은 VPC를 만들지 않습니다. 서브넷은 Internet Gateway로 나가는 public route가 있어야 합니다. 인스턴스에는 공인 IPv4를 붙이지만 **보안 그룹 인바운드는 0개**입니다. 아웃바운드로 SSM·S3·모델 저장소·패키지 서버에 접속합니다. 공인 IPv4 비용도 발생합니다.

~~~bash
export STUDIO_VPC=vpc_REPLACE_WITH_REAL_ID
export STUDIO_SUBNET=subnet_REPLACE_WITH_REAL_ID
export STUDIO_AMI=ami_REPLACE_WITH_REAL_ID
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ec2 describe-images \
  --image-ids "$STUDIO_AMI" --query 'Images[0].[Name,Architecture,RootDeviceName]'
~~~

실제 ID의 `-`를 유지하세요. 위 값은 예시용 자리표시자입니다. 루트 장치 `/dev/sda1`, EBS 기반 Ubuntu 이미지를 사용합니다. 다른 이미지에 맞춘 자동 어댑터는 없습니다.

## 3. 생성: 여기부터 비용 발생

~~~bash
studio create --vpc "$STUDIO_VPC" --subnet "$STUDIO_SUBNET" \
  --ami "$STUDIO_AMI" --instance-type g6e.4xlarge --hours 2
studio status
~~~

전용 리소스: GPU EC2 1대, 암호화된 gp3 루트 디스크 1TB, 비공개 버전 관리 S3, IAM 역할/프로필, 인바운드 없는 보안 그룹, 독립 Scheduler 정지 예약. IMDSv2를 강제합니다. 정지 예약은 생성 시점 +2시간이며 모델 설치 중에도 작동합니다. 설치 시간이 부족하면 정지 후 `start --hours N`으로 새 한도를 명시하세요. 자동 연장은 하지 않습니다.

생성 실패 시 CloudFormation 이벤트를 확인하세요. 기본 롤백이 켜져 있습니다. **롤백이 실패했다면 콘솔에서 잔여 EC2/EBS를 즉시 확인**하고 해당 스택을 삭제하세요. 실패를 성공으로 보고 다음 단계를 진행하지 마세요.

## 4. 소스 배포와 로그인

~~~bash
studio deploy
studio account --username director
studio connect
~~~

`account`는 비밀번호를 숨겨 입력받습니다. 평문은 SSM에 보내지 않고 로컬에서 해시를 계산합니다. 동일 사용자로 다시 실행하면 비밀번호를 교체하고 기존 세션을 무효화합니다. `connect`는 터미널을 점유합니다. 그대로 둔 채 [http://127.0.0.1:8088](http://127.0.0.1:8088)에 접속해 로그인하세요. 로컬 8088이 사용 중이면 기존 서비스를 먼저 종료하거나 `aws.py`의 localPortNumber를 별도 포트로 바꿉니다.

`deploy`는 UI/API만 설치합니다. **GPU 연결/모델 준비/실제 영상 생성 성공은 서로 다릅니다.** [모델 설치](MODELS.md)를 완료하세요. 다른 터미널에서 계속 작업할 때도 1단계의 환경 변수와 `studio` 함수를 다시 설정해야 합니다.

재배포는 소스를 갱신하며 DB와 미디어는 유지합니다. 진행 중 작업이 없을 때 백업 후 실행하세요. 원격에서 수정한 모델 선택은 재배포 시 저장소의 `selection.json`으로 바뀌므로 로컬 설정과 먼저 맞추세요.

## 5. 정지·재시작·상태

~~~bash
studio status
studio stop
# EBS/S3는 유지되고 과금됩니다. 다시 시작할 때 새 정지 한도를 명시합니다.
studio start --hours 2
studio connect
~~~

이 저장소는 영구 상시 GPU를 자동 운영하지 않습니다. `start`는 원래 독립 스택만 시작하고, 정지 예약을 먼저 갱신합니다. 정지/시작 시 NVMe instance-store 캐시는 사라질 수 있습니다. 모델 캐시 복구가 필요하며 EBS에 저장된 프로젝트와는 다릅니다.

## 6. 백업과 복구

~~~bash
# 서버가 running인 동안 실행합니다. API를 잠시 멈춰 SQLite/WAL과 미디어를 함께 보관합니다.
studio backup
~~~

백업은 S3 `backups/`와 로컬 `.runtime/studio-TIMESTAMP.tar.gz`에 저장합니다. SQLite, 계정 해시, 프로젝트, 참조·결과 미디어가 포함되므로 공개하지 마세요. 모델 캐시·가중치·venv는 제외합니다. 생성 작업이 진행 중이지 않은 상태에서 실행하세요. 종료·장애·디스크 부족 상태에서는 성공을 보장하지 않습니다.

복구는 새 스튜디오를 `create`/`deploy`한 뒤 백업을 SSM으로 서버에 전달하고 진행합니다. 로컬에서:

~~~bash
export STUDIO_INSTANCE=$(aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
  cloudformation describe-stacks --stack-name "$STUDIO_STACK" \
  --query 'Stacks[0].Outputs[?OutputKey==`InstanceId`].OutputValue' --output text)
export STUDIO_BUCKET=$(aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
  cloudformation describe-stacks --stack-name "$STUDIO_STACK" \
  --query 'Stacks[0].Outputs[?OutputKey==`BucketName`].OutputValue' --output text)
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" s3 cp \
  .runtime/studio_REPLACE_WITH_BACKUP.tar.gz "s3://$STUDIO_BUCKET/restore/studio.tar.gz"
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ssm start-session --target "$STUDIO_INSTANCE"
~~~

SSM 서버 터미널에서 `BUCKET_NAME`을 실제 버킷 이름으로 바꾸고 실행합니다. 이 작업은 새 서버의 데이터를 덮어쓰므로 **빈 서버에서만** 실행하세요.

~~~bash
sudo systemctl stop scene-studio
sudo -u ubuntu /opt/scene-studio/.venv/bin/python -c \
  "import boto3;boto3.client('s3').download_file('BUCKET_NAME','restore/studio.tar.gz','/tmp/studio-restore.tar.gz')"
sudo tar -xzf /tmp/studio-restore.tar.gz -C /opt/scene-studio
sudo chown -R ubuntu:ubuntu /opt/scene-studio/.runtime
sudo systemctl start scene-studio
exit
~~~

복구 후 `studio account --username director`로 비밀번호와 세션을 교체하세요. 모델·런타임을 다시 준비하기 전에는 복구된 `models.ready`, `fasth3-tested.json`을 삭제하고 [모델 검증](MODELS.md)을 다시 하세요. 참조·영상 백업을 모델 설치 완료의 증거로 사용하지 마세요.

## 7. 전체 삭제: 복구 불가

로컬 백업이 열리는지 먼저 확인합니다.

~~~bash
tar -tzf .runtime/studio_REPLACE_WITH_BACKUP.tar.gz | head
studio destroy --purge-data --confirm-stack "$STUDIO_STACK"
~~~

스크립트는 STS·스택 Project 태그·인스턴스 태그를 확인하고 정확한 서버를 종료합니다. 해당 버킷의 **모든 버전과 삭제 마커**, 미완료 multipart upload를 지우고 스택을 삭제합니다. EC2·루트 EBS·S3·IAM·보안 그룹·Scheduler가 삭제됩니다. 로컬 백업·로그와 사용자가 별도로 만든 VPC/서브넷/스냅샷/모델 구독은 지우지 않습니다.

중단/권한 오류면 CloudFormation이 `DELETE_FAILED`인지 보고 오류를 해결한 뒤 **같은 인자로 재실행**하세요. 수동으로 다른 서비스 리소스를 지우지 마세요. 정지된 서버도 `destroy`로 정리할 수 있습니다.

삭제 확인:

~~~bash
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" cloudformation \
  describe-stacks --stack-name "$STUDIO_STACK"
# 정상 삭제 후: stack does not exist 오류
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ec2 describe-instances \
  --filters Name=tag:Project,Values=sky-drama-studio \
  --query 'Reservations[].Instances[].[InstanceId,State.Name]'
# 방금 삭제한 인스턴스는 terminated. 다른 독립 스택이 있으면 해당 인스턴스는 유지됩니다.
~~~

`.runtime/ACCOUNT-REGION-STACK.json`은 작업 상태이며 삭제 완료 시 제거합니다. 삭제 전 파일을 보관하면 정확한 InstanceId/BucketName/StopSchedule을 직접 점검할 수 있습니다. AWS 비용 화면의 반영 지연은 리소스 잔존 여부와 별개입니다.

### EC2가 종료 대기에서 오래 머무는 경우

백업과 미디어 해시 검사가 끝났고 일반 `destroy`가 종료 대기에서 멈춘 경우에만 [AWS의 강제 종료 방식](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-terminate-methods.html)을 검토합니다. 아래는 **현재 계정·스택 확인이 성공한 경우에만** 해당 스택의 정확한 서버를 선택합니다. OS 종료를 생략하므로 보존할 데이터가 남아 있는 서버에 쓰지 마세요. 기존 `destroy`가 아직 대기 중이라면 종료 확인 후 나머지 정리를 계속합니다. 이미 실패해 끝났다면 마지막 명령으로 재실행합니다.

~~~bash
if studio status; then
  STUDIO_INSTANCE=$(aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
    cloudformation describe-stacks --stack-name "$STUDIO_STACK" \
    --query 'Stacks[0].Outputs[?OutputKey==`InstanceId`].OutputValue' --output text)
  aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ec2 terminate-instances \
    --instance-ids "$STUDIO_INSTANCE" --force --skip-os-shutdown
fi
# 기존 destroy 명령이 종료된 뒤, 필요하면 같은 스택만 다시 정리합니다.
studio destroy --purge-data --confirm-stack "$STUDIO_STACK"
~~~

강제 요청 수락은 실제 삭제 완료와 다릅니다. `terminated`, EBS 삭제와 CloudFormation 삭제까지 확인하세요. 이번 시험에서도 일반 종료 대기가 길어 백업 검사 후 이 방식을 사용했습니다.

## 실제 작업 검증 명령

GPU 설치 후 SSM 터널을 열어 둔 별도 로컬 터미널에서 다음 명령을 실행하면 로그인 비밀번호를 숨겨 입력받아 실제 기획 → 배우 → 이미지 → 영상 → 내보내기 작업을 순서대로 요청합니다. CPU mock을 사용하지 않습니다.

~~~bash
.venv/bin/python scripts/validate-api.py --username director \
  --planner-model planner38 --mode quality --output .runtime/my-validation
~~~

짧은 가상 인물 1명·2컷의 무대사 드라마를 요청하며, 완료되면 `.runtime/my-validation/final.mp4`와 작업별 JSON을 저장하고 FFprobe·전체 디코딩 검사를 실행합니다. 생성 모델의 요청 불이행이나 형식 오류, 메모리 부족 등은 실패로 중단합니다. `acceptReview`는 기술 경로 검사를 위한 명시적 API 옵션이며 얼굴·동작의 품질 승인으로 간주하지 않습니다. 실제 결과를 직접 재생해 검토하세요.

기존 프로젝트의 한 단계만 다시 검증하려면 출력된 project ID와 `--stage plan|cast|storyboard|video|export|download`를 사용합니다. 이미 생성된 특정 장면을 다시 만들 때는 `--stage video --scene-id s1`처럼 선택합니다. FastH3는 실제 smoke 시험 후 `--video-model fasth3`로 선택합니다. 생성 결과에 대사가 있으면 음성 경로를 준비해야 합니다. 이 명령은 AWS 리소스를 자동 삭제하지 않으므로 검증 후 반드시 6~7단계의 백업·삭제를 수행하세요.
