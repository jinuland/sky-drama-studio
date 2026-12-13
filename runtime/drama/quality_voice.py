"""Comparable Korean dialogue voice trials using the same fictional cast and lines."""
import hashlib,json,os,pathlib,subprocess,time,uuid
from .conversation import dialogue_turns
from .audio_pipeline import invoke,measure_recordings
from .conversation_audio import aggregate_checks
from .voice_quality import voice_quality_check
from .performance import for_line
from .inference import ALL_MODELS
from .quality_benchmark import download_states,EVAL

BASELINES=['voice_clone','voice_clone_small','moss_voice','fish_s2','fish_drama3']

def concatenate_voice_cases(folder,cases,audio):
 inputs=[];filters=[]
 for i,case in enumerate(cases):
  inputs+=['-i',str(folder/case['audio'])]
  # apad=pad_dur=0 is indefinite padding on the production ffmpeg build.
  padding=',apad=pad_dur=0.12'if i<len(cases)-1 else ''
  filters.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=mono{padding}[a{i}]')
 filters.append(''.join(f'[a{i}]'for i in range(len(cases)))+f'concat=n={len(cases)}:v=0:a=1[out]')
 expected=sum(c['metadata']['duration']for c in cases)+.12*(len(cases)-1)
 subprocess.run(['ffmpeg','-v','error','-y',*inputs,'-filter_complex',';'.join(filters),'-map','[out]','-fs','64000000',str(folder/audio)],check=True,capture_output=True,timeout=30)
 actual=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(folder/audio)],text=True))
 if abs(actual-expected)>.05:raise ValueError('Voice concatenation duration differs from original speech and gaps')
 return expected

def run_voice_case(project,scene,model,folder,progress,save):
 if model not in [*BASELINES,'moss_ttsd']:raise ValueError('Unknown voice comparison model')
 run=uuid.uuid4().hex[:8];prefix=scene['id']+'-voice-quality-'+model+'-'+run;actors={a['id']:a for a in project['actors']};turns=dialogue_turns(project,scene)
 row={'id':run,'sceneId':scene['id'],'modelKey':model,'kind':'voice','status':'running','turns':turns,'dialogueDirections':scene.get('dialogueDirections',[]),'referenceSHA256':{t['actorId']:hashlib.sha256((folder/actors[t['actorId']]['voiceReference']).read_bytes()).hexdigest()for t in turns}}
 project.setdefault('qualityStudy',{}).setdefault('cases',[]).append(row);save(project);started=time.monotonic()
 try:
  cases=[]
  if model=='moss_ttsd':
   state=download_states().get('OpenMOSS-Team/MOSS-TTSD-v1.0',{})
   if state.get('status')!='downloaded_not_tested':raise ValueError('MOSS-TTSD 다운로드가 아직 완료되지 않았습니다.')
   row.update(repo='OpenMOSS-Team/MOSS-TTSD-v1.0',revision=state['revision'])
   codec=ALL_MODELS['moss_codec'];codec_path=pathlib.Path('/opt/scene-studio/data/models/hub')/('models--'+codec['repo'].replace('/','--'))/'snapshots'/codec['revision']
   audio=prefix+'.wav';ids=list(dict.fromkeys(t['actorId']for t in turns));request={'snapshot':state['path'],'codec':str(codec_path),'output':str(folder/audio),'seed':scene['seed'],'turns':turns,
    'speakers':[{'id':key,'reference':str(folder/actors[key]['voiceReference']),'referenceText':actors[key]['voiceReferenceText']}for key in ids]}
   task=folder/(prefix+'-request.json');task.write_text(json.dumps(request,ensure_ascii=False))
   progress(.1,'MOSS-TTSD · 두 배우의 한국어 대화를 네이티브 생성')
   env={**os.environ,'HF_HOME':'/opt/scene-studio/data/models','HF_HUB_OFFLINE':'1'};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
   with (folder/(prefix+'.log')).open('w')as log:subprocess.run(['/opt/scene-studio/moss-env/bin/python',str(pathlib.Path(__file__).with_name('quality_voice_worker.py')),str(task)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
   meta=json.loads((folder/(audio+'.json')).read_text());row.update(audio=audio,metadata=meta)
   measured=measure_recordings(project,folder,[{'actorId':ids[0],'audio':audio,'text':' '.join(t['text']for t in turns)}],prefix)['cases'][0]
   row.update(wholeTranscript=measured.get('transcript'),wholeNormalizedKoreanCER=measured.get('normalizedKoreanCER'),voiceCheck={'status':'review','note':'전체 대사 인식만 자동 측정했습니다. 네이티브 출력의 화자별 경계와 목소리·억양은 개별 확인이 필요합니다.'},fitsScene=meta['duration']<=scene['duration'],seconds=round(time.monotonic()-started,2))
  else:
   row.update(repo=ALL_MODELS[model]['repo'],revision=ALL_MODELS[model]['revision'])
   for i,turn in enumerate(turns):
    actor=actors[turn['actorId']];name=f'{prefix}-{i}.wav';kind='clone'if model=='voice_clone'else'clone_small'if model=='voice_clone_small'else'moss'if model=='moss_voice'else model
    progress(.1,model+' · '+actor['name']+' 대사 음성 비교')
    meta=invoke(folder,{'kind':kind,'reference':str(folder/actor['voiceReference']),'referenceText':actor['voiceReferenceText'],'text':turn['text'],'performance':for_line(scene,turn['actorId'],turn['text']),'output':str(folder/name)},progress)
    cases.append({**turn,'audio':name,'speakerDuration':meta['duration'],'metadata':meta})
   measured=measure_recordings(project,folder,cases,prefix)['cases']
   if len(measured)!=len(cases):raise ValueError('Voice comparison measurements missing')
   checks=[{**voice_quality_check(m),'actorId':t['actorId'],'text':t['text']}for m,t in zip(measured,cases)]
   audio=prefix+'.wav';duration=concatenate_voice_cases(folder,cases,audio)
   row.update(audio=audio,segments=cases,voiceCheck=aggregate_checks(checks),duration=duration,fitsScene=duration<=scene['duration'],seconds=round(time.monotonic()-started,2))
  row['status']='generated'
 except Exception as exc:row.update(status='failed',error=type(exc).__name__+': '+str(exc)[:400],seconds=round(time.monotonic()-started,2));raise
 finally:save(project)
 return [p.name for p in folder.glob(prefix+'*')if p.is_file()]
