# AWS deployment and full removal

This creates a **new, billable, independent GPU studio**. It does not attach to an existing live-shopping server. A fresh AWS lifecycle test has not been performed for this extraction. The [Korean guide](DEPLOYMENT.md) includes detailed restore steps and troubleshooting.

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

## 4. Stop/start and backup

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

## 5. Irreversible full deletion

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
