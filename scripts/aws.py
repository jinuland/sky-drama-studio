#!/usr/bin/env python3
"""Isolated stack lifecycle; no production resource identifiers or credentials."""
import argparse, datetime as dt, getpass, json, pathlib, re, secrets, shlex, subprocess, tarfile, tempfile, time
import boto3
from botocore.exceptions import ClientError
from botocore.config import Config
ROOT=pathlib.Path(__file__).resolve().parents[1]

def wait_ssm(ssm,instance,commands,timeout=900):
    cid=ssm.send_command(InstanceIds=[instance],DocumentName='AWS-RunShellScript',Parameters={'commands':['set -eu','umask 077']+commands,'executionTimeout':[str(timeout)]})['Command']['CommandId']
    deadline=time.monotonic()+timeout+120
    while time.monotonic()<deadline:
        try:r=ssm.get_command_invocation(CommandId=cid,InstanceId=instance)
        except ssm.exceptions.InvocationDoesNotExist:time.sleep(2);continue
        if r['Status'] not in ('Pending','InProgress','Delayed'):
            if r['Status']!='Success':raise RuntimeError(f'SSM {cid}: {r["Status"]}. Inspect command logs in AWS; do not share credentials.')
            return r.get('StandardOutputContent','')
        time.sleep(3)
    raise TimeoutError(f'SSM {cid} still pending; inspect AWS before retrying.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['create','deploy','status','connect','account','stop','start','backup','destroy'])
    p.add_argument('--profile',required=True);p.add_argument('--region',required=True);p.add_argument('--account-id',required=True)
    p.add_argument('--stack',default='sky-drama-studio');p.add_argument('--vpc');p.add_argument('--subnet');p.add_argument('--ami')
    p.add_argument('--instance-type',choices=['g6e.4xlarge'],default='g6e.4xlarge');p.add_argument('--hours',type=int,default=2)
    p.add_argument('--username',default='director');p.add_argument('--purge-data',action='store_true');p.add_argument('--confirm-stack')
    a=p.parse_args()
    if not re.fullmatch('[A-Za-z][A-Za-z0-9-]{0,100}',a.stack):p.error('Invalid stack name')
    if not 1<=a.hours<=24:p.error('--hours must be 1..24')
    session=boto3.Session(profile_name=a.profile,region_name=a.region)
    identity=session.client('sts').get_caller_identity()
    if identity['Account']!=a.account_id:raise RuntimeError('AWS account mismatch; no mutation performed')
    cf=session.client('cloudformation');ec2=session.client('ec2');ssm=session.client('ssm');s3=session.client('s3',config=Config(signature_version='s3v4',s3={'addressing_style':'virtual'}))
    state=ROOT/'.runtime'/f'{a.account_id}-{a.region}-{a.stack}.json';state.parent.mkdir(exist_ok=True)
    def stop_at():return (dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=a.hours)).strftime('at(%Y-%m-%dT%H:%M:%S)')
    if a.action=='create':
        if not all([a.vpc,a.subnet,a.ami]):p.error('create requires --vpc --subnet --ami (Ubuntu NVIDIA DLAMI x86_64)')
        # Fail before billing when subnet/VPC or image architecture does not match.
        subnet=ec2.describe_subnets(SubnetIds=[a.subnet])['Subnets'][0]
        image=ec2.describe_images(ImageIds=[a.ami])['Images'][0]
        if subnet['VpcId']!=a.vpc or image['Architecture']!='x86_64' or image.get('RootDeviceName')!='/dev/sda1' or image.get('RootDeviceType')!='ebs':p.error('VPC/subnet mismatch or incompatible Ubuntu EBS x86_64 AMI/root device')
        params={'VpcId':a.vpc,'SubnetId':a.subnet,'ImageId':a.ami,'InstanceType':a.instance_type,'StopAt':stop_at()}
        cf.create_stack(StackName=a.stack,TemplateBody=(ROOT/'infra/stack.json').read_text(),Parameters=[{'ParameterKey':k,'ParameterValue':v}for k,v in params.items()],Capabilities=['CAPABILITY_IAM'],Tags=[{'Key':'Project','Value':'sky-drama-studio'}])
        cf.get_waiter('stack_create_complete').wait(StackName=a.stack)
    stack=cf.describe_stacks(StackName=a.stack)['Stacks'][0]
    if {'Key':'Project','Value':'sky-drama-studio'} not in stack.get('Tags',[]):raise RuntimeError('Not a studio-owned stack')
    out={x['OutputKey']:x['OutputValue']for x in stack.get('Outputs',[])}
    state.write_text(json.dumps({'account':a.account_id,'region':a.region,'stack':a.stack,**out},indent=2));state.chmod(0o600)
    if a.action=='create':print('Stack created. GPU billing started; safety stop armed. Next: deploy.');return
    instance=out['InstanceId'];bucket=out['BucketName']
    try:current=ec2.describe_instances(InstanceIds=[instance])['Reservations'][0]['Instances'][0]
    except ClientError as exc:
        if a.action!='destroy' or exc.response['Error']['Code']!='InvalidInstanceID.NotFound':raise
        current={'State':{'Name':'terminated'},'BlockDeviceMappings':[],'Tags':[{'Key':'Project','Value':'sky-drama-studio'}]}
    if not any(t['Key']=='Project'and t['Value']=='sky-drama-studio'for t in current.get('Tags',[])):raise RuntimeError('Instance tag mismatch')
    if a.action=='status':
        print(json.dumps({'instance':instance,'state':current['State']['Name'],'type':current['InstanceType'],'stack':stack['StackStatus']},indent=2))
    elif a.action=='connect':
        subprocess.run(['aws','--profile',a.profile,'--region',a.region,'ssm','start-session','--target',instance,'--document-name','AWS-StartPortForwardingSession','--parameters',json.dumps({'portNumber':['8088'],'localPortNumber':['8088']})],check=True)
    elif a.action=='deploy':
        if current['State']['Name']!='running':raise RuntimeError('Instance must be running')
        ready=False
        for _ in range(60):
            if ssm.describe_instance_information(Filters=[{'Key':'InstanceIds','Values':[instance]}])['InstanceInformationList']:ready=True;break
            time.sleep(10)
        if not ready:raise RuntimeError('SSM agent not registered. Check AMI, outbound internet and IAM; safety stop remains armed.')
        with tempfile.TemporaryDirectory()as tmp:
            archive=pathlib.Path(tmp)/'release.tar.gz'
            with tarfile.open(archive,'w:gz')as tf:
                for directory in ['runtime/drama','public/drama']:
                    for file in sorted((ROOT/directory).rglob('*')):
                        if file.is_file()and '__pycache__'not in file.parts and file.suffix not in ('.pyc',):tf.add(file,arcname=str(file.relative_to(ROOT)))
                for name in ['requirements.txt','scripts/install-server.sh','scripts/model-profile.py','scripts/smoke-fasth3.py']:tf.add(ROOT/name,arcname=name)
            key='releases/'+secrets.token_hex(12)+'.tar.gz';s3.upload_file(str(archive),bucket,key)
            url=s3.generate_presigned_url('get_object',Params={'Bucket':bucket,'Key':key},ExpiresIn=3600)
            wait_ssm(ssm,instance,['install -d /opt/scene-studio',f'curl --fail --silent --show-error {shlex.quote(url)} -o /tmp/scene-release.tar.gz','tar -xzf /tmp/scene-release.tar.gz -C /opt/scene-studio','chown -R ubuntu:ubuntu /opt/scene-studio',f'STUDIO_BUCKET={shlex.quote(bucket)} STUDIO_REGION={shlex.quote(a.region)} bash /opt/scene-studio/scripts/install-server.sh'],1800)
        print('API installed. Next: account, connect. GPU models remain uninstalled until you follow docs/MODELS.md.')
    elif a.action=='account':
        import hashlib
        pw=getpass.getpass('Password (12+ characters): ')
        if len(pw)<12 or pw!=getpass.getpass('Repeat password: '):p.error('Password too short or mismatch')
        salt=secrets.token_hex(16);digest=hashlib.pbkdf2_hmac('sha256',pw.encode(),bytes.fromhex(salt),600000).hex();del pw
        code="import os;from runtime.drama.accounts import Accounts;from runtime.drama.store import Store;s=Store('/opt/scene-studio/.runtime/drama-data');Accounts(s).provision_hash("+repr(a.username)+','+repr(salt)+','+repr(digest)+");s.db.close()"
        wait_ssm(ssm,instance,['cd /opt/scene-studio','sudo -u ubuntu .venv/bin/python -c '+shlex.quote(code)])
        print('Account created/reset; previous sessions revoked. Password was not sent to SSM.')
    elif a.action=='stop':
        ec2.stop_instances(InstanceIds=[instance]);ec2.get_waiter('instance_stopped').wait(InstanceIds=[instance]);print('Stopped; EBS/S3 storage charges continue. Use destroy for full deletion.')
    elif a.action=='start':
        scheduler=session.client('scheduler');r=scheduler.get_schedule(Name=out['StopSchedule'])
        scheduler.update_schedule(Name=out['StopSchedule'],ScheduleExpression=stop_at(),ScheduleExpressionTimezone='UTC',FlexibleTimeWindow=r['FlexibleTimeWindow'],Target=r['Target'],State='ENABLED')
        ec2.start_instances(InstanceIds=[instance]);ec2.get_waiter('instance_running').wait(InstanceIds=[instance]);print('Started with a fresh bounded safety stop. Reconnect via SSM.')
    elif a.action=='backup':
        key='backups/studio-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.tar.gz'
        code="import boto3;boto3.client('s3').upload_file('/tmp/scene-backup.tar.gz',"+repr(bucket)+','+repr(key)+")"
        idle_check="import sqlite3;d=sqlite3.connect('/opt/scene-studio/.runtime/drama-data/studio.sqlite3');assert not d.execute(\"SELECT count(*) FROM jobs WHERE state IN ('queued','running')\").fetchone()[0],'Wait for jobs before backup'"
        wait_ssm(ssm,instance,['cd /opt/scene-studio','.venv/bin/python -B -c '+shlex.quote(idle_check),'systemctl stop scene-studio',"trap 'rm -f /tmp/scene-backup.tar.gz; systemctl start scene-studio' EXIT",'cd /opt/scene-studio','tar -czf /tmp/scene-backup.tar.gz .runtime/drama-data', '.venv/bin/python -B -c '+shlex.quote(code),'rm -f /tmp/scene-backup.tar.gz'])
        dest=ROOT/'.runtime'/pathlib.Path(key).name;s3.download_file(bucket,key,str(dest));dest.chmod(0o600);print('Backup downloaded to '+str(dest))
    elif a.action=='destroy':
        if not a.purge_data or a.confirm_stack!=a.stack:p.error('Irreversible: requires --purge-data --confirm-stack EXACT_STACK_NAME; take backup first')
        if current['State']['Name']!='terminated':
            ec2.terminate_instances(InstanceIds=[instance]);ec2.get_waiter('instance_terminated').wait(InstanceIds=[instance])
        try:
            for page in s3.get_paginator('list_object_versions').paginate(Bucket=bucket):
                objects=[{'Key':o['Key'],'VersionId':o['VersionId']}for kind in ('Versions','DeleteMarkers')for o in page.get(kind,[])]
                for n in range(0,len(objects),1000):
                    result=s3.delete_objects(Bucket=bucket,Delete={'Objects':objects[n:n+1000]})
                    if result.get('Errors'):raise RuntimeError('S3 version deletion failed; rerun destroy after resolving permissions')
            for page in s3.get_paginator('list_multipart_uploads').paginate(Bucket=bucket):
                for u in page.get('Uploads',[]):s3.abort_multipart_upload(Bucket=bucket,Key=u['Key'],UploadId=u['UploadId'])
        except ClientError as exc:
            if exc.response['Error']['Code']!='NoSuchBucket':raise
        for mapping in current.get('BlockDeviceMappings',[]):
            ebs=mapping.get('Ebs',{});volume=ebs.get('VolumeId')
            if not volume:continue
            if not ebs.get('DeleteOnTermination'):
                raise RuntimeError('A manually attached persistent disk requires operator review before stack deletion: '+volume)
            ec2.get_waiter('volume_deleted').wait(VolumeIds=[volume])
        cf.delete_stack(StackName=a.stack);cf.get_waiter('stack_delete_complete').wait(StackName=a.stack)
        state.unlink(missing_ok=True);print('Stack deleted: instance, root disk, bucket versions, IAM, security group, safety schedule. Local backups retained.')

if __name__=='__main__':main()
