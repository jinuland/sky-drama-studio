"""Optional Bedrock story planning. No GPU, credential files or silent model fallback."""
import json,os,pathlib,subprocess,time,uuid
from .story_contract import PLAN_SYSTEM,plan_schema,validate_plan_prose,normalize_generated_dialogue
MODELS={
 'bedrock_gpt_astra':('GPT-6 Astra','global.openai.gpt-6-astra'),
 'bedrock_gpt_sol':('GPT-6.1 Sol','global.openai.gpt-6.1-sol'),
 'bedrock_kimi_k3':('Kimi K3','global.moonshotai.kimi-k3'),
 'bedrock_opus46':('Claude Opus 4.6','global.anthropic.claude-opus-4-6-v1'),
 'bedrock_opus48':('Claude Opus 4.8','global.anthropic.claude-opus-4-8'),
 'bedrock_opus5':('Claude Opus 5','global.anthropic.claude-opus-5')}
def spec(kind):
 name,model=MODELS[kind]
 return {'repo':name,'modelId':model,'provider':'Amazon Bedrock','revision':model,'license':'Hosted API','documentation':'https://docs.aws.amazon.com/bedrock/latest/userguide/models-supported.html'}
def available(folder):
 marker=pathlib.Path(folder)/'bedrock-planners-ready.json'
 try:return json.loads(marker.read_text())
 except (OSError,ValueError):return {}
def parse_response(response):
 stop=response.get('stopReason');text=''.join(x.get('text','')for x in response.get('output',{}).get('message',{}).get('content',[]))
 if stop in ('content_filtered','guardrail_intervened'):raise ValueError('Bedrock 제공자가 생성을 제한했습니다 ('+stop+'). 원문이나 모델을 자동으로 바꾸지 않았습니다.')
 if stop=='max_tokens':raise ValueError('기획 출력이 토큰 한도에서 끝났습니다. 원문을 줄이거나 조용히 자르지 않았습니다.')
 if not text:raise ValueError('Bedrock에서 촬영안 본문을 받지 못했습니다.')
 decoder=json.JSONDecoder()
 for i,char in enumerate(text):
  if char=='{':
   try:value,end=decoder.raw_decode(text[i:])
   except ValueError:continue
   if isinstance(value,dict):return value
 raise ValueError('Bedrock 촬영안 JSON 형식을 확인해 주세요.')
def validate_runtime_budget(value,target_duration):
 total=sum(float(x['editDuration'])for x in value['scenes'])
 if any(not .5<=float(x['editDuration'])<=15 for x in value['scenes']):raise ValueError('개별 샷 편집 길이는 0.5~15초 범위여야 합니다.')
 if target_duration and abs(total-target_duration)>.05:raise ValueError(f'촬영안 편집 길이 합계 {total:g}초가 목표 {target_duration:g}초와 다릅니다. 원문을 임의로 늘이거나 자르지 않았습니다.')

def extend_quiet_runtime(value,target_duration):
 """Allocate a small shortfall to existing silent shots; never trim dialogue."""
 shots=value.get('scenes',[]);total=sum(float(x['editDuration'])for x in shots)
 if not target_duration or total>=target_duration-.05:return None
 gap=target_duration-total
 if gap>target_duration*.15 or any(not .5<=float(x['editDuration'])<=5 for x in shots):return None
 quiet=[(i,x)for i,x in enumerate(shots)if not str(x.get('dialogue','')).strip()and float(x['editDuration'])<5]
 if sum(5-float(x['editDuration'])for _,x in quiet)<gap-.001:return None
 before={i:float(x['editDuration'])for i,x in quiet};remaining=round(gap,3)
 while remaining>.001:
  for i,x in quiet:
   amount=min(.25,5-float(x['editDuration']),remaining)
   x['editDuration']=round(float(x['editDuration'])+amount,3);remaining=round(remaining-amount,3)
   if remaining<=.001:break
 changed=[{'shotNumber':i+1,'before':before[i],'after':x['editDuration']}for i,x in quiet if before[i]!=x['editDuration']]
 record={'sourceSeconds':total,'targetSeconds':target_duration,'method':'extend existing non-dialogue shots within five-second source capacity; spoken shots and story text unchanged','changes':changed}
 value.setdefault('warnings',[]).append(f'편집 시간 조정 제안: 모델 원안 {total:g}초 → {target_duration:g}초. 기존 무대사 컷의 여유 시간만 늘렸으며 대사·사건·화자와 대사 컷 길이는 그대로입니다. 컷별 시간을 검토하세요.')
 return record

def plan(scenario,genre,folder,progress,kind,diagnostic_context=None,target_duration=None):
 if kind not in MODELS:raise ValueError('지원하지 않는 Bedrock 기획 모델입니다.')
 folder=pathlib.Path(folder);folder.mkdir(parents=True,exist_ok=True);prefix='bedrock-plan-'+uuid.uuid4().hex[:8]
 request={'modelId':MODELS[kind][1],'system':[{'text':PLAN_SYSTEM+'\nReturn JSON only matching this schema: '+json.dumps(plan_schema(),ensure_ascii=False)}],
  'messages':[{'role':'user','content':[{'text':'장르: '+genre+'\n시나리오: '+scenario}]}],'inferenceConfig':{'maxTokens':32000 if target_duration and target_duration>=60 else 16000}}
 task=folder/(prefix+'-request.json');task.write_text(json.dumps(request,ensure_ascii=False));task.chmod(0o600)
 progress(.1,MODELS[kind][0]+' · Bedrock에서 촬영 기획 중');started=time.monotonic()
 env={**os.environ,'AWS_MAX_ATTEMPTS':'1','AWS_RETRY_MODE':'standard'}
 result=subprocess.run(['aws','--region',os.environ.get('AWS_DEFAULT_REGION','ap-northeast-2'),'--cli-read-timeout','840','--cli-connect-timeout','10','bedrock-runtime','converse','--cli-input-json','file://'+str(task.resolve()),'--output','json'],env=env,capture_output=True,text=True,timeout=870)
 if result.returncode:
  (folder/(prefix+'-error.txt')).write_text(result.stderr[:3000]);raise ValueError('Bedrock 기획 호출 실패: '+result.stderr.strip()[:350])
 response=json.loads(result.stdout)
 audit={'model':spec(kind),'inferenceConfig':request['inferenceConfig'],'stopReason':response.get('stopReason'),'usage':response.get('usage'),'metrics':response.get('metrics'),'wallSeconds':round(time.monotonic()-started,3),
  'text':''.join(x.get('text','')for x in response.get('output',{}).get('message',{}).get('content',[]))}
 from .planner_diagnostics import write_private
 audit['diagnosticContext']=diagnostic_context
 response_file=folder/(prefix+'-response.json')
 write_private(response_file,json.dumps(audit,ensure_ascii=False,indent=2))
 try:
  value=parse_response(response);validate_plan_prose(value)
  timing=extend_quiet_runtime(value,target_duration)
  if timing:audit['timingAdjustment']=timing
  validate_runtime_budget(value,target_duration)
 except Exception as error:
  audit['validation']={'status':'failed','errorType':type(error).__name__,'message':str(error),'field':getattr(error,'field',None),'reason':getattr(error,'reason',None)}
  write_private(response_file,json.dumps(audit,ensure_ascii=False,indent=2));raise
 audit['validation']={'status':'passed'}
 write_private(response_file,json.dumps(audit,ensure_ascii=False,indent=2))
 for i,actor in enumerate(value['actors']):actor.setdefault('seed',4100+i*183)
 for i,scene in enumerate(value['scenes']):
  scene.update(id=f's{i+1}',duration=max(5.04,float(scene['editDuration'])),generationDuration=max(5.,float(scene['editDuration'])),status='draft',seed=42000+i*179,promptMode='assisted',framingMode='controls')
  scene['dialogue']=normalize_generated_dialogue(scene.get('dialogue',''))
 value['plannerAudit']={k:v for k,v in audit.items()if k!='text'};value['plannerAudit']['response']=prefix+'-response.json'
 return value
