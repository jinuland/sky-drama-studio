"""Private planner output records; shared logs contain references, never prose."""
import json,logging,os,pathlib,re,time

log=logging.getLogger('scene.planner')

def write_private(path,text):
    path=pathlib.Path(path)
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),'w',encoding='utf-8')as stream:stream.write(text)
    path.chmod(0o600)

def record_output(answer,model):
    folder=os.environ.get('SCENE_TASK_DIR')
    if not folder:return
    folder=pathlib.Path(folder)
    write_private(folder/'raw-plan.txt',answer)
    write_private(folder/'plan-diagnostic.json',json.dumps({'task':'plan','model':model,'status':'generated','createdAt':time.time(),'rawOutputFile':'raw-plan.txt','outputCharacters':len(answer)},ensure_ascii=False,indent=2))

def record_failure(folder,error):
    folder=pathlib.Path(folder);file=folder/'plan-diagnostic.json'
    record=json.loads(file.read_text())if file.exists()else{'task':'plan','rawOutputFile':'raw-plan.txt'}
    record.update(status='failed',error={'type':type(error).__name__,'message':str(error),'field':getattr(error,'field',None),'reason':getattr(error,'reason',None)})
    write_private(file,json.dumps(record,ensure_ascii=False,indent=2))

def archive_output(folder,data_root,context):
    if not context:return None
    project=context.get('projectId','');job=context.get('jobId','')
    if not all(isinstance(key,str)and re.fullmatch('[a-f0-9]{32}',key)for key in (project,job)):raise ValueError('Invalid diagnostic context')
    folder=pathlib.Path(folder);project_folder=pathlib.Path(data_root)/project
    if not project_folder.is_dir():raise FileNotFoundError('Project diagnostic directory is unavailable')
    parent=project_folder/'.diagnostics';parent.mkdir(mode=0o700,exist_ok=True);parent.chmod(0o700)
    target=parent/job;target.mkdir(mode=0o700,exist_ok=True);target.chmod(0o700)
    metadata=folder/'plan-diagnostic.json'
    record=json.loads(metadata.read_text())if metadata.exists()else{'task':'plan','status':'failed'if(folder/'error.json').exists()else'completed'}
    if(folder/'error.json').exists():record['status']='failed'
    elif record.get('status')=='generated':record['status']='completed'
    record.update(projectId=project,jobId=job,taskId=folder.name)
    for name in ('raw-plan.txt','error.json'):
        source=folder/name
        if source.exists():write_private(target/name,source.read_text())
    write_private(target/'plan-diagnostic.json',json.dumps(record,ensure_ascii=False,indent=2))
    log.info('Planner diagnostic project=%s job=%s task=%s status=%s field=%s',project,job,folder.name,record['status'],record.get('error',{}).get('field'))
    return target
