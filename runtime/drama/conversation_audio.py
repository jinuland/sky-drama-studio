"""Per-actor TTS, explicit turn timing and independent per-turn output checks."""
import hashlib,json,subprocess,uuid
from .audio_pipeline import invoke,measure_recordings
from .inference import ALL_MODELS
from .voice_quality import voice_quality_check
from .performance import for_line,performance_key

def audio_cache_valid(scene,turns,speakers,folder,model):
    meta=scene.get('voiceMeta',{});versions={a['id']:a.get('voiceVersion',0)for a in speakers}
    expected_version=hashlib.sha256(json.dumps(versions,sort_keys=True).encode()).hexdigest()
    return bool(scene.get('voiceAudio')and(folder/scene['voiceAudio']).is_file()and scene.get('voiceCheck')
        and meta.get('model',{}).get('revision')==ALL_MODELS[model]['revision']and meta.get('voiceVersion')==expected_version
        and meta.get('referenceHashes')=={a['id']:a.get('voiceReferenceHash')for a in speakers}
        and meta.get('performanceKey','')==performance_key(scene)and meta.get('text')==scene.get('dialogue')and abs(meta.get('alignedDuration',-1)-scene['duration'])<.001
        and [(t['actorId'],t['text'])for t in meta.get('turns',[])]==[(t['actorId'],t['text'])for t in turns])

def aggregate_checks(checks):
    return {'status':'matched'if checks and all(c['status']=='matched'for c in checks)else'review','turns':checks,
        'normalizedKoreanCER':max((c['normalizedKoreanCER']for c in checks),default=None)if all(c.get('normalizedKoreanCER')is not None for c in checks)else None,
        'speakerCosine':min((c['speakerCosine']for c in checks if c.get('speakerCosine')is not None),default=None),
        'note':'각 대사를 해당 배우의 기준 음성과 개별 비교했습니다. 두 얼굴의 입 모양·화자 전환 정확도는 별도 검토가 필요합니다.'}

def clone_conversation(project,scene,turns,folder,progress,model):
    if model not in ('fish_s2','voice_clone','voice_clone_small'):raise ValueError('지원하지 않는 대화 음성 모델입니다.')
    actors={a['id']:a for a in project['actors']};prefix=scene['id']+'-conversation-'+uuid.uuid4().hex[:8]
    cases=[];durations=[]
    for i,turn in enumerate(turns):
        actor=actors[turn['actorId']]
        if not actor.get('voiceReference'):raise ValueError('배우 기준 음성을 먼저 만들어 주세요: '+actor['name'])
        name=f'{prefix}-{i}.wav';kind='clone'if model=='voice_clone'else'clone_small'if model=='voice_clone_small'else model
        progress(.1,actor['name']+' · 대사 '+str(i+1)+' 음성 생성')
        meta=invoke(folder,{'kind':kind,'reference':str(folder/actor['voiceReference']),'referenceText':actor['voiceReferenceText'],'text':turn['text'],'performance':for_line(scene,turn['actorId'],turn['text']),'output':str(folder/name)},progress)
        durations.append(meta['duration']);cases.append({**turn,'performance':meta.get('performance',{}),'performanceApplied':meta.get('performanceApplied',False),'synthesisText':meta.get('synthesisText',turn['text']),'audio':name,'speakerDuration':meta['duration']})
    gap=.12;total=sum(durations)+gap*max(0,len(turns)-1);ratio=max(1,total/scene['duration'])
    if ratio>1.3:raise ValueError(f'대화가 장면보다 깁니다 ({total:.1f}초 / 장면 {scene["duration"]:.1f}초). 대사를 줄이거나 장면을 나누세요. 음성을 임의로 자르지 않았습니다.')
    inputs=[];filters=[];labels=[]
    for i,case in enumerate(cases):
        inputs+=['-i',str(folder/case['audio'])]
        pad=gap if i<len(cases)-1 else 0
        filters.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=mono'+(f',apad=pad_dur={pad}'if pad else'')+f'[a{i}]');labels.append(f'[a{i}]')
    filters.append(''.join(labels)+f'concat=n={len(cases)}:v=0:a=1,'+(f'atempo={ratio:.8f},'if ratio>1 else'')+f'apad,atrim=duration={scene["duration"]:.6f}[out]')
    audio=prefix+'-aligned.wav'
    subprocess.run(['ffmpeg','-v','error','-y',*inputs,'-filter_complex',';'.join(filters),'-map','[out]','-ac','1',str(folder/audio)],check=True,capture_output=True,timeout=60)
    cursor=0;timed=[]
    for turn,duration,case in zip(turns,durations,cases):
        timed.append({**turn,'performance':case.get('performance',{}),'performanceApplied':case.get('performanceApplied',False),'synthesisText':case.get('synthesisText',turn['text']),'start':round(cursor/ratio,6),'duration':round(duration/ratio,6),'sourceAudio':case['audio']});cursor+=duration+gap
    measured=measure_recordings(project,folder,cases,prefix)['cases']
    if len(measured)!=len(cases):raise ValueError('대사 구간별 음성 검사 결과가 누락되었습니다.')
    checks=[{**voice_quality_check(row),'actorId':case['actorId'],'text':case['text']}for row,case in zip(measured,cases)]
    versions={a:actors[a].get('voiceVersion',0)for a in dict.fromkeys(t['actorId']for t in turns)}
    meta={'model':ALL_MODELS[model],'turns':timed,'actorIds':list(versions),'voiceVersion':hashlib.sha256(json.dumps(versions,sort_keys=True).encode()).hexdigest(),
        'referenceHashes':{a:actors[a].get('voiceReferenceHash')for a in versions},'performanceKey':performance_key(scene),'text':scene['dialogue'],'sourceAudio':audio,'alignedDuration':scene['duration'],'tempoRatio':ratio}
    scene.update(voiceAudio=audio,voiceMeta=meta,voiceCheck=aggregate_checks(checks))
    return audio,meta

def measure_conversation(project,scene,folder,speech,turns,prefix):
    cases=[]
    for i,turn in enumerate(turns):
        name=f'{prefix}-turn-{i}.wav'
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/speech),'-ss',str(turn['start']),'-t',str(turn['duration']),'-ar','16000','-ac','1',str(folder/name)],check=True,capture_output=True,timeout=60)
        cases.append({'actorId':turn['actorId'],'text':turn['text'],'audio':name,'speakerDuration':turn['duration']})
    whole={'actorId':turns[0]['actorId'],'text':' '.join(t['text']for t in turns),'audio':speech}
    rows=measure_recordings(project,folder,[*cases,whole],prefix)['cases']
    if len(rows)!=len(cases)+1:raise ValueError('대화 구간별 음성 검사 결과가 누락되었습니다.')
    result=aggregate_checks([{**voice_quality_check(row),'actorId':case['actorId'],'text':case['text']}for row,case in zip(rows[:-1],cases)])
    result.update(wholeTranscript=rows[-1].get('transcript'),wholeNormalizedKoreanCER=rows[-1].get('normalizedKoreanCER'))
    cer=result['wholeNormalizedKoreanCER']
    if not isinstance(cer,(int,float))or not 0<=cer<=.15:result['status']='review'
    result['note']+=' 전체 음성도 별도로 인식해 대사 구간 밖의 추가 발화를 검사했습니다.'
    return result

def mux_locked_dialogue(folder,video,audio):
    """Keep native model output, then replace only its audio with the conditioning speech."""
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-of','json',str(folder/video)],text=True))
    duration=float(probe['format']['duration']);name=video.removesuffix('.mp4')+'-voice-locked.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/video),'-i',str(folder/audio),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-af',f'apad,atrim=duration={duration:.8f}','-t',f'{duration:.8f}','-movflags','+faststart',str(folder/name)],check=True,capture_output=True,timeout=120)
    def stream_hash(file):return subprocess.check_output(['ffmpeg','-v','error','-i',str(folder/file),'-map','0:v:0','-c','copy','-f','hash','-hash','sha256','-'],text=True).strip()
    source_hash=stream_hash(video);final_hash=stream_hash(name)
    if source_hash!=final_hash:raise ValueError('음성을 교체하는 동안 영상 스트림이 변경되었습니다.')
    speech=name.removesuffix('.mp4')+'-speech.wav'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/name),'-vn','-ar','16000','-ac','1',str(folder/speech)],check=True,capture_output=True,timeout=60)
    metadata={'mode':'replace model audio with the exact cloned conditioning dialogue','inputVideo':video,'inputAudio':audio,'videoStreamSHA256':source_hash,'videoStreamUnchanged':True,'duration':duration}
    (folder/(name+'.json')).write_text(json.dumps(metadata,indent=2))
    return name,speech,metadata
