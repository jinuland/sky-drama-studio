"""Queued FastH3 native A/V generation and preserved comparison trials."""
import copy, hashlib, json, os, pathlib, subprocess, time, uuid
from PIL import Image
from .audio_pipeline import clone_dialogue, design_voices, dialogue_text, measure_recordings
from .characters import is_human, with_character_review
from .direction import CAMERAS, frame_directive
from .prompting import video_prompt
from .performance import performance_key
from .lipsync import check_dub
from .voice_quality import voice_quality_check
from .inference import ALL_MODELS
from .conversation import dialogue_turns, reference_actors
from .shot_state import continuity_prompt
from .video_timing import scene_frames,generation_seconds

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = json.loads(pathlib.Path(__file__).with_name('fasth3.json').read_text())

def prepare(project, scene, folder, progress, save):
    visible = [a for a in project['actors'] if a['id'] in scene['actorIds']]
    turns=dialogue_turns(project,scene)
    speaker_ids=list(dict.fromkeys(t['actorId']for t in turns))
    speakers=[next(a for a in project['actors']if a['id']==key)for key in speaker_ids]
    design_voices({**project,'actors':speakers}, folder, progress, lambda _:save(project))
    speaker = dict(speakers[0])
    working = copy.deepcopy(scene)
    working['duration']=generation_seconds(scene)
    working['actorIds'] = speaker_ids
    cached=working.get('voiceMeta',{})
    voice_model=project.get('productionVoiceModel','fish_s2')
    if voice_model not in ['fish_s2','voice_clone','voice_clone_small']:raise ValueError('지원하지 않는 제작 음성 모델입니다.')
    if len(turns)>1:
        from .conversation_audio import clone_conversation, audio_cache_valid
        if audio_cache_valid(working,turns,speakers,folder,voice_model):audio,voice_meta=working['voiceAudio'],cached
        else:audio,voice_meta=clone_conversation(project,working,turns,folder,progress,voice_model)
        speaker['_dialogueTurns']=voice_meta['turns']
    elif (working.get('voiceAudio') and (folder/working['voiceAudio']).is_file() and working.get('voiceCheck')
        and cached.get('referenceHash')==speaker.get('voiceReferenceHash') and cached.get('voiceVersion')==speaker.get('voiceVersion')
        and cached.get('model',{}).get('revision')==ALL_MODELS[voice_model]['revision']
        and cached.get('performanceKey','')==performance_key(scene)and cached.get('text')==dialogue_text(scene) and abs(cached.get('alignedDuration',0)-working['duration'])<.001):
        audio,voice_meta=working['voiceAudio'],cached
    else:
        working['dialogue']=turns[0]['text']
        audio, voice_meta = clone_dialogue(project, working, folder, progress, voice_model)
    references = reference_actors(project,scene,turns)
    timing=voice_meta.get('turns')or[{**turns[0],'start':0.,'duration':min(scene['duration'],voice_meta.get('duration',scene['duration'])/max(1,voice_meta.get('tempoRatio',1)))}]
    per_turn=scene.get('dialogueReferenceMode')=='per_turn'and len(turns)<=3
    prompt_scene=scene if per_turn else{**scene,'dialogueReferenceMode':'combined'}
    prompt=video_prompt(prompt_scene,'fasth3',references,speaker,'\n'.join(t['text']for t in turns),turns=timing)['prompt']
    per_turn_files=[]
    if per_turn:
        raw_turns=voice_meta.get('turns')or[{'sourceAudio':voice_meta['sourceAudio'],'duration':voice_meta.get('duration',2)}]
        for turn in raw_turns:
            source=turn['sourceAudio'];seconds=turn['duration']*voice_meta.get('tempoRatio',1)
            if seconds<2:
                padded=pathlib.Path(source).stem+'-reference-min2.wav'
                if not(folder/padded).exists():subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/source),'-af','apad,atrim=duration=2','-ar','48000','-ac','1',str(folder/padded)],check=True,capture_output=True,timeout=30)
                source=padded
            per_turn_files.append(source)
    return {'audios':[str(folder/name)for name in per_turn_files]if per_turn else[], 'dialogueReferenceMode':'per_turn'if per_turn else'combined', 'images':[str(folder/a['portrait']) for a in references]+[str(folder/scene['image'])],
        'audio':None if per_turn else str(folder/audio),'prompt':prompt,'frames':scene_frames(scene),'seed':scene['seed'],'width':480 if scene.get('aspectRatio')=='9:16'else 864,'height':864 if scene.get('aspectRatio')=='9:16'else 480}, working, speaker, visible

def singularity_prompt(scene,references,speaker,audio,reference_mode):
    turns=dialogue_turns({"actors":references},scene)
    number=next(i+1 for i,a in enumerate(references)if a['id']==speaker['id'])
    tags=' '.join(f'<Subject {i+1}> is the adult actor in <Picture {i+1}>. Identity only; use the supplied scene composition rather than the portrait pose.'for i,a in enumerate(references))
    voice='[reference generation + audio reference] <Audio 1>: reference. Use its voice timbre only, not its recorded words.'if audio else'Native Korean dialogue with a natural understated adult voice.'
    if reference_mode=='dialogue':voice='[reference generation + audio reuse] <Audio 1>: fully_copy. Preserve its exact dialogue, voice and pauses; do not repeat the words.'
    prompt=(f'subject_definitions: {tags} <Picture {len(references)+1}> is the scene composition. '
        f'summary: {voice} A cinematic drama shot matching the supplied scene style. '
        f'retention_analysis: Preserve identities, costumes, specified prop states and screen geography. '
        f'detailed_description: {scene.get("visualPrompt","")} {scene.get("motionPrompt","")} '
        f'<Subject {number}> (S1) says ONCE: <d>[Korean] {turns[0]["text"]}</d>. '
        f'Finish the line naturally before {max(1,float(scene.get("editDuration",scene.get("duration",5)))-1):.2f} seconds, then close lips and react silently. No extra words or narration. '
        'overall_soundscape: Subtle ambience of the depicted location, natural movement sounds and breathing under clear dialogue. '
        'non_diegetic_music: None.')
    state=continuity_prompt(scene,'video')
    return prompt+('\n'+state if state else '')

def prepare_singularity(project,scene,folder,progress,save):
    """Native dialogue; actor audio is timbre guidance, never a replacement track."""
    design_voices(project,folder,progress,save)
    turns=dialogue_turns(project,scene);references=reference_actors(project,scene,turns);visible=[a for a in project['actors']if a['id']in scene['actorIds']]
    speaker=copy.deepcopy(next(a for a in project['actors']if a['id']==turns[0]['actorId']))
    if len(turns)>1:
        # Reuse the existing, measured multi-speaker conditioning path.
        payload,working,speaker,visible=prepare(project,scene,folder,progress,save)
        return payload,working,speaker,visible
    reference_mode=scene.get('nativeVoiceReferenceMode','actor')
    audio=str(folder/speaker['voiceReference'])if reference_mode!='none'else None
    cloned_working=None
    if reference_mode=='dialogue':
        _,cloned_working,_,_=prepare(project,scene,folder,progress,save)
        audio=str(folder/cloned_working['voiceAudio'])
    prompt=singularity_prompt(scene,references,speaker,audio,reference_mode)
    working=copy.deepcopy(scene);working.update(voiceAudio=speaker['voiceReference'],voiceMeta={'model':{'repo':'actor voice timbre reference'},'duration':0,'sourceAudio':speaker['voiceReference'],'conditioningOnly':True},voiceCheck={'status':'review','note':'Timbre reference input, not a synthesized dialogue track.'})
    if cloned_working is not None:working=cloned_working
    payload={'images':[str(folder/a['portrait'])for a in references]+[str(folder/scene['image'])],'audio':audio,'prompt':prompt,'frames':scene_frames(scene),'seed':scene['seed'],'width':480 if scene.get('aspectRatio')=='9:16'else 864,'height':864 if scene.get('aspectRatio')=='9:16'else 480}
    return payload,working,speaker,visible

def invoke(payload, folder, name, progress):
    task = folder / name.replace('.mp4','-task.json')
    task.write_text(json.dumps({**payload,'output':str(folder/name)},ensure_ascii=False))
    env = {**os.environ,'PYTHONUNBUFFERED':'1','HF_HOME':str(ROOT/'data/models')}
    env.pop('PYTORCH_ALLOC_CONF',None); env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
    base_h3=payload.get('modelKey')=='minimax_h3'
    backend='MiniMax H3'if base_h3 else'Singularity v2'if payload.get('modelKey')=='singularity_v2'else'FastH3'
    progress(.25,backend+' · 모델 로딩과 실제 생성 시간을 측정합니다.')
    with (folder/name.replace('.mp4','.log')).open('w') as log:
        process = subprocess.Popen([str(ROOT/'fasth3-env/bin/python'),str(pathlib.Path(__file__).with_name('fasth3_worker.py')),str(task)],env=env,stdout=log,stderr=subprocess.STDOUT)
        started=time.monotonic(); last=''
        try:
            while process.poll() is None:
                if time.monotonic()-started > 7200: raise TimeoutError('FastH3 generation exceeded 120 minutes')
                status=folder/name.replace('.mp4','.progress.json')
                if status.exists():
                    try:current=json.loads(status.read_text())
                    except (OSError,json.JSONDecodeError):current=None
                    if current and current['stage']!=last:
                        last=current['stage'];progress(.5,backend+' · '+last+' 완료 · '+str(current['timings'][last])+'초')
                time.sleep(2)
            if process.returncode: raise RuntimeError(backend+' 실제 추론에 실패했습니다. 원본 로그와 입력을 보관했습니다: '+name.replace('.mp4','.log'))
        except BaseException:
            if process.poll() is None: process.terminate(); process.wait(timeout=30)
            raise
    metadata=json.loads((folder/(name+'.json')).read_text())
    metadata['promptAudit']={'route':payload.get('modelKey','fasth3'),'prompt':payload['prompt']}
    return metadata

def verify(project, scene, folder, name, metadata, speaker, visible, checker, progress):
    progress(.88,('MiniMax H3'if metadata.get('modelKey')=='minimax_h3'else'Singularity v2'if metadata.get('modelKey')=='singularity_v2'else'FastH3')+' · 전체 프레임과 MP4의 실제 음성을 검사합니다.')
    refs={a['id']:Image.open(folder/a['portrait']).convert('RGB') for a in visible if is_human(a)}
    check=with_character_review(check_dub(folder/name,refs,checker,folder),visible)
    speech=name.replace('.mp4','-speech.wav')
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/name),'-vn','-ar','16000','-ac','1',str(folder/speech)],check=True,capture_output=True,timeout=60)
    from .native_timing import measure as measure_native_timing
    requested=dialogue_turns(project,scene)
    try:timing=measure_native_timing(project,scene,folder,name,speech,requested)
    except Exception as error:timing={'status':'review','error':str(error)[:500]}
    metadata['nativeDialogueTiming']=timing
    if timing.get('status')=='aligned':
        from .conversation_audio import measure_conversation
        voice_check=measure_conversation(project,scene,folder,speech,timing['turns'],name.removesuffix('.mp4')+'-native-aligned')
        voice_check.update(timingSource='actual generated audio / Whisper word timestamps',conditioningTimesUsed=False)
    elif speaker.get('_dialogueTurns'):
        from .conversation_audio import measure_conversation
        voice_check=measure_conversation(project,scene,folder,speech,speaker['_dialogueTurns'],name.removesuffix('.mp4')+'-speech')
        voice_check.update(status='review',timingSource='conditioning timing only; native alignment unavailable',conditioningTimesUsed=True)
    else:
        measured=measure_recordings(project,folder,[{'actorId':speaker['id'],'audio':speech,'text':dialogue_text(scene)}],name.removesuffix('.mp4')+'-speech')['cases'][0]
        voice_check=voice_quality_check(measured)
        voice_check.update(timingSource='whole clip; native word timing unavailable',conditioningTimesUsed=False)
    metadata.update(continuity=scene.get('continuity'),inputImage=scene['image'],inputImageHash=hashlib.sha256((folder/scene['image']).read_bytes()).hexdigest(),
        referenceHashes={a['id']:a['referenceHash'] for a in visible},castVersion=project['castVersion'])
    return check,speech,voice_check

def compare(project, scene, folder, checker, progress, save, repeats=2):
    started=time.monotonic()
    payload,working,speaker,visible=prepare(project,scene,folder,progress,save)
    run=uuid.uuid4().hex[:8]; rows=[]
    for index in range(repeats):
        name=f'{scene["id"]}-fasth3-{run}-{index+1}.mp4'
        metadata=invoke(payload,folder,name,progress)
        check,speech,voice_check=verify(project,scene,folder,name,metadata,speaker,visible,checker,progress)
        row={'modelKey':'fasth3','model':SPEC,'sceneId':scene['id'],'status':'generated','video':name,
            'audio':speech,'contactSheet':check['contactSheet'],'faceCheck':check,'metadata':metadata,
            'voiceCheck':voice_check,'sourceVoiceCheck':working['voiceCheck'],
            'voiceMeta':working['voiceMeta'],'seconds':metadata['totalSeconds'],'trial':index+1}
        rows.append(row)
        project.setdefault('benchmarks',{})['fasth3']={'run':run,'cases':rows,'complete':False}
        save(project)
    report={'run':run,'cases':rows,'complete':True,'endToEndSeconds':round(time.monotonic()-started,2),
        'baseline':{'video':scene.get('video'),'metadata':scene.get('videoMeta'),'faceCheck':scene.get('videoCheck')},
        'note':'Same saved scene and cast references. FastH3 is reference-to-video with native audio; K6 is first-frame I2V without audio. Both trials launch fresh processes; trial 2 may benefit from the OS file cache, not a GPU-resident service. Creature appearance requires visual review.'}
    (folder/f'fasth3-{run}-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report

def native_scene(project,scene,folder,checker,progress,save,audio_mode='native',model_key='fasth3'):
    if audio_mode not in ('native','locked_clone'):raise ValueError('Unknown dialogue audio mode')
    if model_key=='singularity_v2'and audio_mode!='native':raise ValueError('Singularity v2는 생성 원본 음성을 유지하는 방식으로 시험 중입니다. 음성 교체를 선택하지 마세요.')
    if not str(scene.get('dialogue','')).strip():return ambience_scene(project,scene,folder,checker,progress,save,model_key=model_key)
    payload,working,speaker,visible=(prepare_singularity if model_key=='singularity_v2'else prepare)(project,scene,folder,progress,save)
    if model_key!='fasth3':payload['modelKey']=model_key
    # Persist validated conditioning before inference so OOM retries reuse the same audio.
    for field in ('voiceAudio','voiceMeta','voiceCheck'):scene[field]=copy.deepcopy(working[field])
    save(project)
    name=f'{scene["id"]}-{model_key}-{uuid.uuid4().hex[:8]}.mp4'
    if scene.get('video'):
        from .shot_repair import snapshot_take
        snapshot_take(scene,'video_regenerate_'+model_key)
    metadata=invoke(payload,folder,name,progress)
    check,speech,voice_check=verify(project,scene,folder,name,metadata,speaker,visible,checker,progress)
    evidence=[metadata['nativeDialogueTiming']['report']]if metadata.get('nativeDialogueTiming',{}).get('report')else[]
    if audio_mode=='native':
        metadata.update(nativeVoiceCheck=voice_check,audioMode='native_unmodified',postGenerationAudioReplacement=False)
        if scene.get('video'):
            scene.setdefault('videoHistory',[]).append({k:copy.deepcopy(v)for k,v in scene.items()if k in ['video','videoMeta','videoCheck','dubbedVideo','dubMeta','dubCheck','dubVoiceAudio','dubVoiceCheck']})
        scene.update(video=name,videoMeta=metadata,videoCheck=check,duration=metadata['frames']/metadata['fps'],
            voiceAudio=working['voiceAudio'],voiceMeta=working['voiceMeta'],voiceCheck=working['voiceCheck'],
            dubbedVideo=name,dubMeta={'model':metadata.get('model',SPEC),'nativeAudio':True,'audioMode':'native_unmodified','inputAudio':metadata.get('audioReference',pathlib.Path(payload['audio']).name if payload.get('audio')else None),'postGenerationAudioReplacement':False,'lipSyncStatus':'unverified_native_av'},
            dubCheck=check,dubVoiceAudio=speech,dubVoiceCheck=voice_check,status='dubbed')
        project.pop('export',None);save(project)
        progress(1,'생성된 영상과 원본 음성을 함께 보존했습니다. 대사와 입 모양을 검토해 주세요.')
        return list(dict.fromkeys([name,name+'.json',name.replace('.mp4','.wav'),speech,check['contactSheet'],*evidence,*[pathlib.Path(path).name for path in payload.get('audios',[])],working['voiceAudio'],working['voiceMeta'].get('sourceAudio',working['voiceAudio']),speaker['voiceReference'],*[t['sourceAudio']for t in working['voiceMeta'].get('turns',[])]]))
    from .conversation_audio import mux_locked_dialogue,measure_conversation
    progress(.94,'영상 원본을 보존하고 배우의 고정된 대화 음성을 최종 영상에 적용합니다.')
    final,final_speech,mux_meta=mux_locked_dialogue(folder,name,working['voiceAudio'])
    if working.get('voiceMeta',{}).get('turns'):
        final_voice=measure_conversation(project,scene,folder,final_speech,working['voiceMeta']['turns'],name.removesuffix('.mp4')+'-locked-voice')
    else:
        measured=measure_recordings(project,folder,[{'actorId':speaker['id'],'audio':final_speech,'text':dialogue_text(scene)}],name.removesuffix('.mp4')+'-locked-voice')['cases'][0]
        final_voice=voice_quality_check(measured)
    metadata['nativeVoiceCheck']=voice_check
    if scene.get('video'):
        scene.setdefault('videoHistory',[]).append({k:copy.deepcopy(v) for k,v in scene.items() if k in ['video','videoMeta','videoCheck','dubbedVideo','dubMeta','dubCheck','dubVoiceAudio','dubVoiceCheck']})
    scene.update(video=name,videoMeta=metadata,videoCheck=check,duration=metadata['frames']/metadata['fps'],
        voiceAudio=working['voiceAudio'],voiceMeta=working['voiceMeta'],voiceCheck=working['voiceCheck'],
        dubbedVideo=final,dubMeta={'model':metadata.get('model',SPEC),'nativeAudio':False,'inputAudio':working['voiceAudio'],'voiceVersion':working['voiceMeta']['voiceVersion'],'audioMode':'locked_clone','lipSyncStatus':'unverified_audio_replacement','mux':mux_meta},
        dubCheck={**check,'sourceVideo':final,'videoStreamUnchanged':True},dubVoiceAudio=final_speech,dubVoiceCheck=final_voice,status='dubbed')
    project.pop('export',None);save(project)
    return list(dict.fromkeys([name,name+'.json',name.replace('.mp4','.wav'),speech,final,final+'.json',final_speech,check['contactSheet'],working['voiceAudio'],working['voiceMeta']['sourceAudio'],speaker['voiceReference'],
        *[t['sourceAudio']for t in working['voiceMeta'].get('turns',[])],*[a['voiceReference']for a in project['actors']if a['id']in working['voiceMeta'].get('actorIds',[])]]))

def ambience_payload(project,scene,folder,model_key='fasth3'):
    """One shared no-dialogue prompt for preview and actual generation."""
    if not scene.get('image'):raise ValueError('장면 이미지를 먼저 만들어 주세요.')
    actors=[a for a in project['actors']if a['id']in scene.get('actorIds',[])]
    roles=' '.join(f'Picture {i+1} is the identity reference for Subject {i+1}, not pose, framing or background.'for i,a in enumerate(actors))
    prompt=(roles+f' Picture {len(actors)+1} is the scene composition reference. '+scene.get('visualPrompt','')+' '+scene.get('motionPrompt','')+' '+frame_directive(scene)+' '+CAMERAS.get(scene.get('camera'),'Locked-off camera.')+' Preserve the specified visible subjects, costumes, props and spatial continuity. One continuous shot. No speech, words, narration, singing or music. Visible mouths remain closed except for the specified non-speaking action. Only scene-appropriate environmental sound.')
    if model_key=='singularity_v2':
        sound=scene.get('ambientSoundPrompt') or 'Quiet environmental ambience of the depicted location and the explicitly depicted physical movements only'
        prompt=(f'subject_definitions: {roles} Picture {len(actors)+1} is the scene composition reference. '
            'summary: A single continuous cinematic observation of the supplied scene. '
            'retention_analysis: Preserve the supplied composition, visible subjects, costumes and object states. '
            f'detailed_description: {scene.get("visualPrompt","")} {scene.get("motionPrompt","")} '
            f'{frame_directive(scene)} {CAMERAS.get(scene.get("camera"),"Locked-off camera.")} '
            f'overall_soundscape: The entire soundtrack contains only these sounds and nothing else: {sound}. '
            'No spoken words in any language, no narration, no voice-over, no singing. '
            'non_diegetic_music: None.')
    state=continuity_prompt(scene,'video')
    if state:prompt+='\n'+state
    return {'images':[str(folder/a['portrait'])for a in actors]+[str(folder/scene['image'])],'audio':None,'prompt':prompt,'frames':scene_frames(scene),'seed':scene['seed'],'width':480 if scene.get('aspectRatio')=='9:16'else 864,'height':864 if scene.get('aspectRatio')=='9:16'else 480}

def ambience_scene(project,scene,folder,checker,progress,save,model_key='fasth3'):
    """Reference-based action, insert and environment shots need no TTS speaker."""
    payload=ambience_payload(project,scene,folder,model_key)
    if model_key!='fasth3':payload['modelKey']=model_key
    actors=[a for a in project['actors']if a['id']in scene.get('actorIds',[])]
    name=f'{scene["id"]}-fasth3-ambience-{uuid.uuid4().hex[:8]}.mp4';meta=invoke(payload,folder,name,progress)
    refs={a['id']:Image.open(folder/a['portrait']).convert('RGB')for a in actors if is_human(a)}
    check=with_character_review(check_dub(folder/name,refs,checker,folder,require_audio=False),actors)
    if scene.get('video'):scene.setdefault('videoHistory',[]).append({k:copy.deepcopy(v)for k,v in scene.items()if k in ['video','videoMeta','videoCheck','dubbedVideo','dubMeta','dubCheck','dubVoiceAudio','dubVoiceCheck']})
    from .store import invalidate_dub
    invalidate_dub(scene)
    meta.update(audioMode='native_ambience',postGenerationAudioReplacement=False,conditions={'actorReferenceImages':len(actors),'dialogueTTS':False,'firstFrame':False},castVersion=project['castVersion'])
    scene.update(video=name,videoMeta=meta,videoCheck=check,duration=meta['frames']/meta['fps'],status='video_ready');project.pop('export',None);save(project)
    from .non_dialogue import ensure_speech_free
    selected=ensure_speech_free(scene,folder);save(project)
    return [name,name+'.json',name.replace('.mp4','.wav'),check['contactSheet'],*selected]

def animate_references(project,scene,folder,engine,progress,save):
    """Create animation-specific immutable references before the video trial."""
    if project.get('animationReferencesReady'):return
    for actor in project['actors']:
        if actor.get('visualStyle')=='animation3d':continue
        started=time.monotonic()
        casting={**actor,'visualStyle':'animation3d','visualPrompt':'Clearly stylized 3D animation design with appealing exaggerated facial proportions, large expressive eyes, simplified rounded shapes, sculpted smooth skin. '+actor['visualPrompt']}
        image=engine.portrait(casting,progress)
        name=f'{actor["id"]}-animation-{uuid.uuid4().hex[:8]}.png';image.save(folder/name)
        actor.setdefault('candidates',[]).append({k:actor.get(k)for k in ['portrait','referenceHash','portraitModel','visualPrompt','description','seed']})
        actor.update(sourcePortrait=actor['portrait'],portrait=name,portraitModel=ALL_MODELS['portrait'],referenceHash=hashlib.sha256((folder/name).read_bytes()).hexdigest(),visualStyle='animation3d',animationSeconds=round(time.monotonic()-started,2))
        actor['candidates'].append({k:actor.get(k)for k in ['portrait','referenceHash','visualPrompt','description','seed','visualStyle']})
        save(project)
    scene['visualStyle']='animation3d'
    actors=[a for a in project['actors']if a['id']in scene['actorIds']]
    started=time.monotonic()
    image=engine.scene(scene,actors,[Image.open(folder/a['portrait']).convert('RGB')for a in actors],scene['seed'],progress,'image21')
    name=f'{scene["id"]}-animation-{uuid.uuid4().hex[:8]}.png';image.save(folder/name)
    scene.update(image=name,status='image_ready',castVersion=project['castVersion'],imageCheck={'status':'review','method':'animation character visual review','note':'스타일 변환한 캐릭터는 머리·나이·의상·색·슬라임 형태를 직접 비교합니다. 사람 얼굴 점수를 애니메이션 동일성 점수로 해석하지 않습니다.'})
    scene['imageMeta']={'model':ALL_MODELS['image21'],'visualStyle':'animation3d','seconds':round(time.monotonic()-started,2),'references':{a['id']:a['referenceHash']for a in actors},'castVersion':project['castVersion']}
    project['animationReferencesReady']=True;project['castLocked']=True;save(project)
    engine.clear()
