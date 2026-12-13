# AWS deployment and full removal

This creates a **new, billable, independent GPU studio**. It does not attach to an existing live-shopping server. A real isolated AWS test is documented in [VALIDATION.md](VALIDATION.md), including the exact tested scope and limitations. The [Korean guide](DEPLOYMENT.md) includes detailed restore steps and troubleshooting.

## 1. Prerequisites and account

Install Git, Python 3.11+, AWS CLI v2 and the [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html). Your deployer needs CloudFormation, EC2, IAM, S3, Scheduler and SSM permissions, plus at least 16 G/VT On-Demand vCPUs of quota. Configure your own AWS profile; never commit credentials.

~~~bash
git clone https://github.com/jinuland/sky-drama-studio.git
cd sky-drama-studio
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# If using IAM Identity Center:
aws configure sso --profile YOUR_PROFILE
aws sso login --profile YOUR_PROFILE
export STUDIO_PROFILE=YOUR_PROFILE
export STUDIO_REGION=ap-northeast-2
export STUDIO_ACCOUNT=YOUR_12_DIGIT_ACCOUNT_ID
export STUDIO_STACK=my-drama-studio
aws --profile "$STUDIO_PROFILE" sts get-caller-identity --query Account --output text
studio() {
  .venv/bin/python scripts/aws.py "$@" \
    --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
    --account-id "$STUDIO_ACCOUNT" --stack "$STUDIO_STACK"
}
~~~

Verify the returned account matches your intended account. Every lifecycle command checks STS and refuses a mismatch. Repeat these exports/function in each new terminal.

## 2. Create infrastructure

Select your existing VPC, an internet-connected public subnet in that VPC, and an **Ubuntu 22.04/24.04 NVIDIA GPU DLAMI, x86_64, EBS root `/dev/sda1`**, with the `ubuntu` user, SSM Agent, NVIDIA driver and CUDA 12.8. Check Marketplace terms and regional availability. The template does not discover or create your VPC/subnet.

~~~bash
export STUDIO_VPC=YOUR_VPC_ID
export STUDIO_SUBNET=YOUR_SUBNET_ID
export STUDIO_AMI=YOUR_UBUNTU_NVIDIA_DLAMI_ID
studio create --vpc "$STUDIO_VPC" --subnet "$STUDIO_SUBNET" \
  --ami "$STUDIO_AMI" --instance-type g6e.4xlarge --hours 2
studio status
~~~

Billing starts here: one GPU EC2, encrypted 1TB gp3 root disk, public IPv4, private versioned S3, instance role/profile, zero-ingress security group and fixed-time stop schedule. A public IP supports outbound downloads/SSM; no inbound application or SSH ports are exposed. Creation defaults to rollback on failure. If rollback fails, inspect the exact stack's remaining instances/disks immediately.

The independent stop remains active during downloads and compilation. `--hours` accepts 1–24. There is no automatic extension. Stopping does not delete storage.

## 3. Deploy, account and access

~~~bash
studio deploy
studio account --username director
studio connect
~~~

The account command prompts privately and transmits only a salted password hash to SSM. Reusing the username resets its password and revokes sessions. Keep the tunnel terminal open and browse to [localhost:8088](http://127.0.0.1:8088). If that local port is occupied, close the existing service or deliberately change the local port in the script.

Deployment installs the API/UI only. Follow [MODELS.md](MODELS.md) to select/install the baseline, initialize voice runtimes and technically smoke-test FastH3 if needed. Review actual output before relying on readiness markers. Model installation can be lengthy and may require additional access/license approvals. No GPU performance claim is implied by a working web UI.

Redeploy only while idle and after backup. Source deployment replaces model-selection source files; preserve intentional local/remote recipe changes first.

### Install the tested baseline on the server

In a separate local terminal with the same `STUDIO_*` exports:

~~~bash
export STUDIO_INSTANCE=$(aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
  cloudformation describe-stacks --stack-name "$STUDIO_STACK" \
  --query 'Stacks[0].Outputs[?OutputKey==`InstanceId`].OutputValue' --output text)
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ssm start-session --target "$STUDIO_INSTANCE"
~~~

Run these commands **inside that server shell**, not on your laptop:

~~~bash
sudo systemctl stop scene-studio
sudo -iu ubuntu
cd /opt/scene-studio
export SCENE_DATA=/opt/scene-studio/.runtime/drama-data
nvidia-smi
ls /usr/local/cuda-12.8
.venv/bin/python scripts/model-profile.py baseline
bash runtime/drama/bootstrap.sh
bash runtime/drama/bootstrap_voice.sh
sudo systemctl restart scene-studio
~~~

This explicitly selects the tested Qwen3.8-27B NF4 / FLUX / Qwen Image Edit / Wan2.2 baseline plus Qwen voice models. It does not prepare every research adapter. Downloads, compilation and first reads of large voice weights can take many minutes; the independent stop remains armed throughout. Keep the API idle/stopped during package installation.

For native talking video, also install FastH3 and run its real A/V smoke test using an authorized fictional reference image copied to the server:

~~~bash
cd /opt/scene-studio
sudo install -d -o ubuntu -g ubuntu /opt/dlami/nvme/scene-fasth3
.venv/bin/python runtime/drama/bootstrap_fasth3.py
.venv/bin/python scripts/smoke-fasth3.py --image /opt/scene-studio/reference.png
sudo systemctl restart scene-studio
~~~

The default FastH3 runtime uses CUDA 12.8. Technical readiness is written only after actual generation, A/V stream checks, full decoding and non-silent audio. Voice identity and lip sync still require review. Model licenses and exact pinned revisions are listed in [MODELS.md](MODELS.md).

## 4. Run real generation and MP4 export

After installing the baseline models, keep `studio connect` running in another terminal:

~~~bash
.venv/bin/python scripts/validate-api.py --username director \
  --planner-model planner38 --mode quality \
  --output .runtime/my-validation
~~~

The command privately prompts for the password, then calls the real API in order: plan → cast → storyboard → video → export. It downloads `final.mp4`, saves project/job records, checks streams with FFprobe and fully decodes the file with FFmpeg. Install FFmpeg/FFprobe locally first. The default story is two silent five-second shots; the export contains a silent AAC track. `acceptReview` is an explicit technical test override, **not quality approval**. Listen to and visually review the output yourself.

To retry only one existing scene, keep the project ID from the output and use `--project-id ID --stage video --scene-id s1`. For FastH3, install and successfully smoke-test its separate runtime first, add a named line through the UI, then pass `--video-model fasth3`. Export afterwards with `--project-id ID --stage export`. Never run multiple GPU trials concurrently on this single-GPU server. Keep `.runtime/` reports and passwords private.

## 5. Stop/start and backup

~~~bash
studio status
studio stop
# EBS/S3/public address charges may continue as applicable.
studio start --hours 2
studio connect
# While idle and running:
studio backup
~~~

`start` arms a new bounded independent stop before starting the owned instance. Instance-store/NVMe caches can disappear across stops and must be repopulated. Project state lives on EBS. The backup command briefly stops the API, archives SQLite/WAL, accounts and project media, uploads to S3 and downloads a private copy under `.runtime/`. It excludes model caches and Python environments. Do not publish that archive.

For restore, deploy an empty new studio, upload the local archive to its private bucket, stop the API, extract `.runtime/drama-data` under `/opt/scene-studio`, restore `ubuntu` ownership, restart and reset the operator account. Exact commands are in the [restore section](DEPLOYMENT.md#6-백업과-복구). Remove restored readiness markers until the GPU environments and models have been verified on the new machine.

## 6. Irreversible full deletion

Check the local archive before deleting:

~~~bash
tar -tzf .runtime/studio_REPLACE_WITH_BACKUP.tar.gz | head
studio destroy --purge-data --confirm-stack "$STUDIO_STACK"
aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" cloudformation \
  describe-stacks --stack-name "$STUDIO_STACK"
# Expected after successful deletion: stack does not exist.
~~~

The script verifies account/stack/instance ownership, terminates the exact instance, deletes all S3 versions/delete markers and incomplete multipart uploads, then deletes the CloudFormation stack including IAM, security group and stop schedule. The root EBS disk has DeleteOnTermination. Local backups and separately created VPCs/subnets/snapshots/subscriptions are not removed.

If interrupted or denied, inspect `DELETE_FAILED`, fix the specific permission/resource problem and rerun the same command. Never delete unrelated services. The `.runtime/ACCOUNT-REGION-STACK.json` file records exact resource identifiers until successful deletion. Keep a copy for independent verification. Cost-dashboard reporting delays are not evidence that deleted resources remain running.


### Long termination waits

After verifying your private backup and media hashes, a stuck test instance can use [AWS force termination](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-terminate-methods.html). Skipping OS shutdown discards unflushed data; use it only for the exact disposable server you intend to delete. The conditional first runs the account/ownership checks:

~~~bash
if studio status; then
  STUDIO_INSTANCE=$(aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" \
    cloudformation describe-stacks --stack-name "$STUDIO_STACK" \
    --query 'Stacks[0].Outputs[?OutputKey==`InstanceId`].OutputValue' --output text)
  aws --profile "$STUDIO_PROFILE" --region "$STUDIO_REGION" ec2 terminate-instances \
    --instance-ids "$STUDIO_INSTANCE" --force --skip-os-shutdown
fi
# If the earlier destroy is still waiting, let it continue. After it exits,
# rerun only if resources remain:
studio destroy --purge-data --confirm-stack "$STUDIO_STACK"
~~~

An accepted termination request is not completion. Verify the instance is terminated, its disk is deleted, and the stack is gone. This validation used force termination after a long graceful-shutdown wait and a verified backup.
