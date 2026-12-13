"""Serialized study cases preserve inputs, failures, revisions and every generated file."""
import hashlib,json,os,pathlib,subprocess,time,uuid
from PIL import Image
from .lipsync import check_dub
from .prompting import video_prompt

EVAL=pathlib.Path('/opt/scene-evaluation')
MODEL_REPOS={'wan_vace14':'Wan-AI/Wan2.1-VACE-14B-diffusers','wan_i2v14':'Wan-AI/Wan2.2-I2V-A14B-Diffusers','hunyuan_custom':'tencent/HunyuanCustom','hunyuan15_i2v':'hunyuanvideo-community/HunyuanVideo-1.5-Diffusers-480p_i2v','fasth3_reference':'FastVideo/FastH3-Omni-Comfy','fasth3_native':'FastVideo/FastH3-Omni-Comfy','minimax_h3_reference':'MiniMaxAI/MiniMax-H3','kandinsky6':'kandinskylab/Kandinsky-6.0-Pro-distill-5s-Diffusers'}

def download_states():
    merged={}
    for path in sorted(EVAL.glob('download-status*.json')):
        try:merged.update(json.loads(path.read_text()))
        except (FileNotFoundError,json.JSONDecodeError):continue
    return merged

def run_case(project,scene,kind,folder,checker,progress,save):
 if kind not in MODEL_REPOS:raise ValueError('Unknown quality study model')
 state=download_states().get(MODEL_REPOS[kind],{})
 if kind in ('fasth3_reference','fasth3_native'):
  from .fasth3 import SPEC
  marker=json.loads((folder.parent/'fasth3-tested.json').read_text())
  if marker.get('ready')and marker.get('revision')==SPEC['revision']:state={'status':'downloaded_not_tested','revision':SPEC['revision'],'path':None}
 if kind in ('minimax_h3_reference','kandinsky6'):
  from .inference import ALL_MODELS
  spec=ALL_MODELS['minimax_h3'if kind=='minimax_h3_reference'else kind]
  state={'status':'downloaded_not_tested','revision':spec['revision'],'path':None}
 if state.get('status')!='downloaded_not_tested':raise ValueError('이 비교 모델의 가중치 다운로드가 아직 완료되지 않았습니다.')
 run=uuid.uuid4().hex[:8];prefix=scene['id']+'-quality-'+kind+'-'+run
 actors=[a for a in project['actors']if a['id']in scene['actorIds']]
 request={'kind':kind,'snapshot':state['path'],'output':str(folder/(prefix+'.mp4')),'image':str(folder/scene['image']),'portraits':[str(folder/a['portrait'])for a in actors],
  'prompt':video_prompt(scene,'kandinsky6')['prompt'],'seed':scene['seed']}
 task=folder/(prefix+'-request.json');task.write_text(json.dumps(request,ensure_ascii=False,indent=2))
 files=[scene['image'],*[a['portrait']for a in actors]]
 row={'id':run,'sceneId':scene['id'],'modelKey':kind,'repo':MODEL_REPOS[kind],'revision':state['revision'],'status':'running','seed':scene['seed'],
  'inputSHA256':{name:hashlib.sha256((folder/name).read_bytes()).hexdigest()for name in files},'prompt':request['prompt'],'request':task.name}
 study=project.setdefault('qualityStudy',{});study.setdefault('cases',[]).append(row);save(project)
 started=time.monotonic();logfile=folder/(prefix+'.log')
 try:
  env={**os.environ,'HF_HOME':str(EVAL/'hf-home'),'HF_DEACTIVATE_ASYNC_LOAD':'1','OMP_NUM_THREADS':'4'}
  env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
  if kind=='kandinsky6':
   from .inference import Inference
   from diffusers.utils import export_to_video
   frames,metadata=Inference().video(scene,Image.open(request['image']).convert('RGB'),'quality',progress,'kandinsky6')
   export_to_video(frames,request['output'],fps=24,quality=8);metadata['conditions']={'firstFrame':True,'actorReferenceImages':0}
   logfile.write_text('Existing pinned production I2V pipeline executed in isolated child.');command=None;cwd=folder
  elif kind=='minimax_h3_reference':
   from .conversation import dialogue_turns
   turns=dialogue_turns(project,scene)if scene.get('dialogue')else[]
   if turns:
    prompt=video_prompt(scene,'fasth3',actors,actors[0],'\n'.join(t['text']for t in turns),turns=scene.get('voiceMeta',{}).get('turns',turns))['prompt']
    if not scene.get('voiceAudio'):raise ValueError('동일 조건의 기준 대화 음성을 먼저 생성해 주세요.')
   else:
    tags=' '.join(f'<Subject {i+1}> is the specific actor in <Picture {i+1}>: {a["visualPrompt"]}.'for i,a in enumerate(actors))
    prompt=f'subject_definitions: {tags} <Picture {len(actors)+1}> is the scene reference. summary: A continuous identity-preserving shot. retention_analysis: Retain actor identities. detailed_description: {scene["visualPrompt"]} {scene["motionPrompt"]} overall_soundscape: No speech or dialogue. non_diegetic_music: None.'
   request.update(images=[*request['portraits'],request['image']],portrait=request['portraits'][0],audio=str(folder/scene['voiceAudio'])if turns else None,prompt=prompt,steps=31,width=1344,height=768)
   task.write_text(json.dumps(request,ensure_ascii=False,indent=2))
   command=[os.sys.executable,str(pathlib.Path(__file__).with_name('minimax_worker.py')),str(task)];cwd=pathlib.Path(__file__).resolve().parents[2]
  elif kind=='fasth3_native':
   from .fasth3 import invoke
   from .conversation import dialogue_turns
   from .direction import frame_directive
   from .performance import video_performance
   turns=dialogue_turns(project,scene)
   if len(turns)!=1:raise ValueError('This controlled native-audio study requires one dialogue turn')
   speaker=next(a for a in project['actors']if a['id']==turns[0]['actorId'])
   reference_mode=scene.get('nativeVoiceReferenceMode','none')
   if reference_mode not in ('none','actor','dialogue'):raise ValueError('Unknown native voice reference mode')
   audio=str(folder/speaker['voiceReference'])if reference_mode=='actor'else str(folder/scene['voiceAudio'])if reference_mode=='dialogue'else None
   tags=' '.join(f'<Picture {i+1}> identifies {a["name"]}.'for i,a in enumerate(actors))
   voice_cue='Use Audio 1 only as the speaker timbre reference. Its recorded words are not dialogue for this scene.'if audio else'Generate a natural adult Korean voice for this character.'
   prompt=(f'{tags} <Picture {len(actors)+1}> gives the scene setting and composition. '
    f'A continuous cinematic fictional drama shot. {scene["visualPrompt"]} {frame_directive(scene)} '
    f'{video_performance(scene.get("dialogueDirections",[]),{a["id"]:a["name"]for a in project["actors"]})} '
    f'{voice_cue} The character speaks Korean exactly once: "{turns[0]["text"]}". '
    'Finish the line naturally, then close the mouth and react silently. No additional speech or music. Quiet location ambience.')
   if scene.get('nativeAnonymousLabels'):
    # Controlled follow-up: preserve all conditions but remove speaker-name labels.
    # Some native A/V outputs spoke those labels before the literal dialogue.
    for a in actors:prompt=prompt.replace(a['name'],'the referenced person')
   if scene.get('nativeStudyPrompt'):prompt=scene['nativeStudyPrompt']
   payload={'images':[str(folder/a['portrait'])for a in actors]+[request['image']],'audio':audio,'prompt':prompt,'seed':scene['seed'],'width':480 if scene.get('aspectRatio')=='9:16'else 864,'height':864 if scene.get('aspectRatio')=='9:16'else 480}
   metadata=invoke(payload,folder,prefix+'.mp4',progress)
   metadata.update(audioMode='native_unmodified',voiceReferenceMode=reference_mode,lipSyncStatus='unverified_native_av',conditions={'firstFrame':False,'actorReferenceImages':len(actors),'dialogueTTS':reference_mode=='dialogue','postGenerationAudioReplacement':False})
   command=None;cwd=folder
  elif kind=='fasth3_reference':
   from .fasth3 import invoke
   tags=' '.join(f'<Subject {i+1}> is the specific actor in <Picture {i+1}>: {a["visualPrompt"]}.'for i,a in enumerate(actors))
   payload={'images':[str(folder/a['portrait'])for a in actors]+[request['image']],'audio':None,'prompt':f'subject_definitions: {tags} <Picture {len(actors)+1}> is the scene composition reference. summary: Identity-consistent continuous shot. retention_analysis: Retain each actor face, hair, age and clothes throughout turns and occlusion. detailed_description: {scene["visualPrompt"]} {scene["motionPrompt"]} overall_soundscape: No speech or dialogue. Quiet scene ambience only. non_diegetic_music: None.','seed':scene['seed'],'width':864,'height':480}
   metadata=invoke(payload,folder,prefix+'.mp4',progress);metadata['conditions']={'firstFrame':False,'actorReferenceImages':len(actors)}
   command=None;cwd=folder
  elif kind=='hunyuan_custom':
   if not(EVAL/'hunyuan-env-ready').exists():raise ValueError('HunyuanCustom 독립 실행 환경이 아직 준비되지 않았습니다.')
   vendor=EVAL/'vendors/HunyuanCustom-4d84cfe9cec99afa739d82b5c6b5026b9406ffe8';snapshot=pathlib.Path(state['path']);native_out=folder/(prefix+'-native');native_out.mkdir()
   if len(actors)==1:ref=request['portraits'][0]
   else:
    # The native CLI takes one image. Preserve its reference-board adaptation explicitly.
    board=Image.new('RGB',(512*len(actors),512),'white')
    from PIL import ImageOps
    for i,p in enumerate(request['portraits']):board.paste(ImageOps.fit(Image.open(p).convert('RGB'),(512,512)),(i*512,0))
    ref=str(folder/(prefix+'-reference-board.png'));board.save(ref);row['referenceAdaptation']='side-by-side portrait board required by native single-image CLI'
   env.update(MODEL_BASE=str(snapshot/'models'),DISABLE_SP='1',CPU_OFFLOAD='1',PYTHONPATH=str(vendor))
   command=[str(EVAL/'envs/hunyuan-custom/bin/python'),str(vendor/'hymm_sp/sample_gpu_poor.py'),'--ref-image',ref,'--pos-prompt',request['prompt'],'--neg-prompt','low quality, changing identity, deformed face, watermark, subtitles','--ckpt',str(snapshot/'models/hunyuancustom_720P/mp_rank_00_model_states_fp8.pt'),'--video-size','512','896','--sample-n-frames','129','--infer-steps','30','--seed',str(scene['seed']),'--flow-shift-eval-video','13.0','--save-path',str(native_out),'--use-fp8','--cpu-offload']
   cwd=vendor
  else:
   command=[os.sys.executable,'-m','runtime.drama.quality_worker',str(task)];cwd=pathlib.Path(__file__).resolve().parents[2]
  progress(.1,kind+' · 배우 유지 품질 비교 추론')
  if command is not None:
   with logfile.open('w')as log:subprocess.run(command,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=5400)
  if kind=='hunyuan_custom':
   produced=list(native_out.rglob('*.mp4'))
   if len(produced)!=1:raise ValueError('HunyuanCustom 영상 출력 파일을 확인해 주세요.')
   import shutil
   shutil.copy2(produced[0],request['output']);metadata={'kind':kind,'dtype':'official FP8 + CPU offload','codeRevision':'4d84cfe9cec99afa739d82b5c6b5026b9406ffe8','frames':129,'fps':24,'steps':30,'conditions':{'firstFrame':False,'actorReferenceImages':len(actors)},'referenceAdaptation':row.get('referenceAdaptation')}
  elif kind=='minimax_h3_reference':
   metadata=json.loads(pathlib.Path(request['output']+'.json').read_text());metadata['conditions']={'firstFrame':False,'actorReferenceImages':len(actors)}
  elif kind not in ('fasth3_reference','fasth3_native','kandinsky6'):metadata=json.loads(pathlib.Path(request['output']).with_suffix('.json').read_text())
  progress(.85,kind+' · 전체 프레임의 배우 얼굴 비교')
  row['prompt']=metadata.get('prompt',metadata.get('promptAudit',{}).get('prompt',request['prompt']))
  row['promptSHA256']=hashlib.sha256(row['prompt'].encode()).hexdigest()
  check=check_dub(pathlib.Path(request['output']),{a['id']:Image.open(folder/a['portrait']).convert('RGB')for a in actors},checker,folder,require_audio=False)
  row.update(status='generated',video=pathlib.Path(request['output']).name,faceCheck=check,metadata=metadata,seconds=round(time.monotonic()-started,2),log=logfile.name)
  if kind=='fasth3_native':
   from .audio_pipeline import measure_recordings
   from .voice_quality import voice_quality_check
   speech=prefix+'-speech.wav'
   subprocess.run(['ffmpeg','-v','error','-y','-i',request['output'],'-vn','-ar','16000','-ac','1',str(folder/speech)],check=True,capture_output=True,timeout=60)
   measured=measure_recordings(project,folder,[{'actorId':speaker['id'],'audio':speech,'text':turns[0]['text']}],prefix+'-voice')['cases'][0]
   row.update(audio=speech,voiceCheck=voice_quality_check(measured),audioMode='native_unmodified',voiceReferenceMode=reference_mode)
  if kind=='minimax_h3_reference'and scene.get('dialogue')and scene.get('voiceMeta',{}).get('turns'):
   from .conversation_audio import measure_conversation
   speech=prefix+'-speech.wav'
   subprocess.run(['ffmpeg','-v','error','-y','-i',request['output'],'-vn','-ar','16000','-ac','1',str(folder/speech)],check=True,capture_output=True,timeout=60)
   row['voiceCheck']=measure_conversation(project,scene,folder,speech,scene['voiceMeta']['turns'],prefix+'-voice-check')
 except Exception as exc:
  row.update(status='failed',error=type(exc).__name__+': '+str(exc)[:400],seconds=round(time.monotonic()-started,2),log=logfile.name)
  raise
 finally:save(project)
 return [p.name for p in folder.glob(prefix+'*')if p.is_file()]
