#!/usr/bin/env python3
"""Exercise real studio jobs and download the exported MP4. Requires installed GPU models."""
import argparse,getpass,hashlib,json,pathlib,subprocess,time
import httpx
p=argparse.ArgumentParser();p.add_argument('--base-url',default='http://127.0.0.1:8088');p.add_argument('--username',default='director');p.add_argument('--password-file');p.add_argument('--output',default='.runtime/validation');p.add_argument('--project-id');p.add_argument('--scene-id');p.add_argument('--stage',choices=['all','plan','cast','storyboard','video','export','download'],default='all');p.add_argument('--planner-model',choices=['planner','planner38'],default='planner38');p.add_argument('--video-model',choices=['video','fasth3'],default='video');p.add_argument('--mode',choices=['preview','quality'],default='preview');p.add_argument('--scenario-file');a=p.parse_args()
out=pathlib.Path(a.output);out.mkdir(parents=True,exist_ok=True)
client=httpx.Client(base_url=a.base_url,timeout=60)
def call(method,path,body=None):
 # Retry reads only: a disconnected POST may already have created a GPU job.
 for attempt in range(3):
  try:
   r=client.request(method,path,json=body);break
  except httpx.TransportError:
   if method!='GET' or attempt==2:raise
   time.sleep(2)
 if not r.is_success:raise RuntimeError(str(r.status_code)+' '+path+' '+r.text[:500])
 return r.json()
call('POST','/api/auth/login',{'username':a.username,'password':pathlib.Path(a.password_file).read_text().strip()if a.password_file else getpass.getpass('Studio password: ')})
health=call('GET','/api/health');(out/'health.json').write_text(json.dumps(health,ensure_ascii=False,indent=2))
if a.project_id:key=a.project_id
else:
 scenario=pathlib.Path(a.scenario_file).read_text()if a.scenario_file else '10초 무대사 휴먼 드라마. 20대 한국 여성 민서가 조용한 서점의 책상에서 오래된 편지를 발견하고 희미하게 미소 짓는다. 등장인물은 민서 한 명뿐이다. 첫 컷은 서점과 민서의 미디엄 샷 5초, 둘째 컷은 편지를 들어 바라보는 민서 5초다. 대사는 없고 자막으로 말하지 않는다. 평범한 현대 옷과 따뜻한 낮빛. 정확히 두 컷으로 구성한다.'
 key=call('POST','/api/projects',{'scenario':scenario,'genre':'휴먼 드라마','targetDuration':10,'aspectRatio':'16:9','storyMode':'faithful'})['id']
print('Project:',key,flush=True)
report={'projectId':key,'plannerModel':a.planner_model,'model':a.video_model,'mode':a.mode,'stages':[]}
report_path=out/'api-validation.json'
def save(project):
 (out/'project.json').write_text(json.dumps(project,ensure_ascii=False,indent=2));report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
def job(kind,**options):
 start=time.monotonic();response=call('POST',f'/api/projects/{key}/generate',{'kind':kind,**options})
 project=call('GET',f'/api/projects/{key}');before=project['jobs'];job_id=response.get('jobId')or response.get('id')or response.get('job',{}).get('id')or before[-1]['id']
 last=None
 while time.monotonic()-start<2400:
  project=call('GET',f'/api/projects/{key}');row=next((x for x in project['jobs']if x['id']==job_id),project['jobs'][-1])
  state=(row.get('state'),row.get('message'))
  if state!=last:print(kind,*state,flush=True);last=state
  if row['state']in ('done','complete','completed','failed','cancelled'):
   report['stages'].append({'kind':kind,'seconds':round(time.monotonic()-start,3),'job':row});save(project)
   if row['state']not in ('done','complete','completed'):raise RuntimeError(kind+' failed: '+str(row.get('error',row)))
   return project
  time.sleep(3)
 raise TimeoutError(kind+' still running; inspect state and clean up AWS resources')
if a.stage in ('all','plan'):job('plan',plannerModel=a.planner_model)
if a.stage in ('all','cast'):job('cast')
if a.stage in ('all','storyboard'):job('storyboard',imageModel='image')
if a.stage in ('all','video'):job('video',sceneId=a.scene_id or '',videoModel=a.video_model,mode=a.mode,acceptReview=True,voiceModel='voice_clone')
if a.stage in ('all','export'):job('export',acceptReview=True,silent=False)
if a.stage in ('all','export','download'):
 project=call('GET',f'/api/projects/{key}');name=project['export']['video'];r=client.get(f'/api/projects/{key}/media/{name}');r.raise_for_status();video=out/'final.mp4';video.write_bytes(r.content)
 probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)]))
 subprocess.run(['ffmpeg','-v','error','-i',str(video),'-f','null','-'],check=True)
 report.update(output={'file':'final.mp4','sha256':hashlib.sha256(r.content).hexdigest(),'bytes':len(r.content),'probe':probe},qualityReview='pending human audio/visual review; acceptReview is an API override, not a quality approval')
 save(project);print('MP4 downloaded and fully decoded:',video,flush=True)
client.post('/api/auth/logout');client.close()
