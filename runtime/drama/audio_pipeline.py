"""Persistent actor voice references and isolated voice-clone subprocesses."""
import hashlib, json, os, pathlib, re, subprocess, time, uuid
from .inference import CANDIDATES
from .voice_quality import voice_quality_check
from .characters import is_human,can_speak
from .performance import for_line,performance_key

ROOT = pathlib.Path(__file__).resolve().parents[2]
REFERENCE_TEXT = '안녕하세요. 제 목소리로 오늘의 이야기를 시작할게요. 잠시 멈춰서 제 이야기를 들어 주세요.'

def invoke(folder, payload, progress):
    task = folder / ('voice-task-' + uuid.uuid4().hex + '.json')
    task.write_text(json.dumps(payload, ensure_ascii=False)); task.chmod(0o600)
    envdir = 'moss-env' if payload['kind'] == 'moss' else 'voice-env'
    executable = ROOT / envdir / 'bin/python'
    fish = payload['kind'] in ['fish_s2','fish_drama3']
    if fish: executable = pathlib.Path('/opt/dlami/nvme/scene-fish-env/bin/python')
    if not executable.exists(): raise ValueError('음성 모델 실행 환경을 준비하고 있습니다.')
    logfile = task.with_suffix('.log')
    env = {**os.environ, 'HF_HOME': str(ROOT / 'data/models')}
    env.pop('PYTORCH_ALLOC_CONF', None); env.pop('PYTORCH_CUDA_ALLOC_CONF', None)
    with logfile.open('w') as log:
        subprocess.run([str(executable), str(pathlib.Path(__file__).with_name('fish_worker.py' if fish else 'voice_worker.py')), '--request', str(task)], stdout=log, stderr=subprocess.STDOUT, check=True, timeout=900, env=env)
    meta=json.loads(pathlib.Path(payload['output'] + '.json').read_text())
    import numpy as np
    from scipy.io import wavfile
    rate,samples=wavfile.read(payload['output'])
    if np.issubdtype(samples.dtype,np.integer):samples=samples.astype('float32')/np.iinfo(samples.dtype).max
    rms=float(np.sqrt(np.mean(np.square(samples.astype('float64')))))
    if not np.isfinite(samples).all() or len(samples)<rate*0.3 or rms<0.0001:raise ValueError('생성된 음성이 비어 있거나 무음입니다.')
    meta.update(rms=round(rms,5),peak=round(float(np.max(np.abs(samples))),5),clippedFraction=round(float(np.mean(np.abs(samples)>=0.999)),5))
    return meta

def measure_recordings(project,folder,cases,prefix):
    metric_request={'references':{a['id']:str(folder/a['voiceReference']) for a in project['actors'] if a.get('voiceReference')},
                    'referenceTexts':{a['id']:a['voiceReferenceText'] for a in project['actors'] if a.get('voiceReference')},
                    'cases':[{**c,'path':str(folder/c['audio'])} for c in cases if c.get('audio')],
                    'output':str(folder/(prefix+'-metrics.json'))}
    task=folder/(prefix+'-metric-task.json');task.write_text(json.dumps(metric_request,ensure_ascii=False))
    env={**os.environ,'HF_HOME':str(ROOT/'data/models')};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
    with (folder/(prefix+'-metrics.log')).open('w') as log:
        subprocess.run([str(ROOT/'.venv/bin/python'),str(pathlib.Path(__file__).with_name('audio_metrics.py')),'--request',str(task)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
    return json.loads(pathlib.Path(metric_request['output']).read_text())

def design_voices(project, folder, progress, save):
    for i, actor in enumerate(project['actors']):
        if not can_speak(actor): continue
        if actor.get('voiceReference'): continue
        progress(i / len(project['actors']), actor['name'] + ' 배우의 고정 목소리를 설계합니다.')
        name = f'{actor["id"]}-voice-reference-{uuid.uuid4().hex[:8]}.wav'
        prompt = f'A native Korean adult speaker matching this fictional character: {actor["visualPrompt"]}. Natural intimate dramatic dialogue, clear Korean pronunciation, warm expressive voice, restrained emotion, consistent tone. This is one adult voice, no music or sound effects.'
        prompt=(actor.get('voiceDescription') or prompt)+' '+(actor.get('dialect') or '')
        reference_text=actor.get('voiceReferenceScript') or REFERENCE_TEXT
        meta = invoke(folder, {'kind': 'design', 'text': reference_text, 'instruct': prompt, 'output': str(folder / name)}, progress)
        actor.update(voiceReference=name, voiceReferenceText=reference_text, voiceReferenceHash=hashlib.sha256((folder/name).read_bytes()).hexdigest(), voiceModel=CANDIDATES['voice_design'], voiceVersion=actor.get('voiceVersion', 0) + 1, voiceMeta=meta)
        save(project)

def dialogue_text(scene):
    line = re.sub(r'[「」“”\"]', '', str(scene.get('dialogue', ''))).strip()
    if ':' in line: line = line.split(':', 1)[1].strip()
    line = re.sub(r'\([^)]*\)', '', line).strip()
    if not re.search('[가-힣]', line): raise ValueError('한국어 대사를 먼저 입력해 주세요.')
    return line

def clone_dialogue(project, scene, folder, progress, model='voice_clone'):
    from .conversation import dialogue_turns
    turns = dialogue_turns(project, scene)
    speakers = set(t['actorId'] for t in turns)
    if len(speakers) != 1: raise ValueError('단일 음성 복제는 한 명의 대사만 사용해 주세요.')
    actor = next(a for a in project['actors'] if a['id'] in speakers)
    if not actor.get('voiceReference'): raise ValueError('배우 기준 음성을 먼저 만들어 주세요.')
    name = f'{scene["id"]}-voice-{uuid.uuid4().hex[:8]}.wav'
    text = dialogue_text(scene)
    voice_kind = 'moss' if model == 'moss_voice' else 'clone_small' if model == 'voice_clone_small' else model if model in ['fish_s2','fish_drama3'] else 'clone'
    meta = invoke(folder, {'kind': voice_kind, 'reference': str(folder / actor['voiceReference']), 'referenceText': actor['voiceReferenceText'], 'text': text, 'performance':for_line(scene,actor['id'],text),'output': str(folder / name)}, progress)
    duration = scene['duration']; ratio = meta['duration'] / duration
    if ratio > 1.3: raise ValueError(f'대사가 영상보다 깁니다 ({meta["duration"]:.1f}초). 대사를 더 짧게 수정해 주세요.')
    aligned = name.replace('.wav', '-aligned.wav')
    filters = ([] if ratio <= 1 else [f'atempo={ratio:.6f}']) + ['apad', f'atrim=duration={duration:.6f}']
    subprocess.run(['ffmpeg', '-y', '-i', str(folder / name), '-af', ','.join(filters), '-ar', '48000', '-ac', '1', str(folder / aligned)], check=True, capture_output=True, timeout=60)
    speaker_duration=min(duration,meta['duration']/max(1,ratio)+.1)
    meta.update(performanceKey=performance_key(scene),actorId=actor['id'], voiceVersion=actor['voiceVersion'], reference=actor['voiceReference'], referenceHash=actor.get('voiceReferenceHash'), alignedDuration=duration, alignedSampleRate=48000, tempoRatio=max(1, ratio), sourceAudio=name,speakerWindowSeconds=round(speaker_duration,5))
    scene.update(voiceAudio=aligned, voiceMeta=meta)
    progress(0.25,'생성된 대사와 배우 목소리를 다시 비교합니다.')
    result=measure_recordings(project,folder,[{'actorId':actor['id'],'audio':aligned,'text':text,'speakerDuration':speaker_duration}],name.removesuffix('.wav'))['cases'][0]
    scene['voiceCheck']=voice_quality_check(result)
    return aligned, meta

def compare_voices(project, folder, progress, save):
    design_voices(project, folder, progress, save)
    run = uuid.uuid4().hex[:8]; cases = []
    lines = [['오랜만이야. 정말 너 맞아?', '십 년 동안 널 기다렸어.'], ['나도 이 순간을 기다렸어.', '이번에는 떠나지 않을게.']]
    model_keys = ['voice_clone','moss_voice','fish_s2','fish_drama3']
    previous = project.get('benchmarks',{}).get('voice',{}).get('cases',[])
    count = len(model_keys) * len(project['actors']) * 2
    for model_key in model_keys:
        for i, actor in enumerate(project['actors']):
            for j, line in enumerate(lines[i]):
                progress(len(cases)/count, actor['name'] + ' · ' + model_key + ' · 한국어 대사 비교')
                name = f'voice-compare-{run}-{model_key}-{actor["id"]}-{j}.wav'
                row = {'actorId': actor['id'], 'modelKey': model_key, 'model': CANDIDATES[model_key], 'text': line, 'reference': actor['voiceReference']}
                cached = next((c for c in previous if c.get('status') == 'generated' and c.get('model') == CANDIDATES[model_key] and c.get('actorId') == actor['id'] and c.get('text') == line and c.get('reference') == actor['voiceReference'] and (folder/c.get('audio','')).is_file()),None)
                if cached: cases.append(cached); continue
                try:
                    voice_kind = 'moss' if model_key == 'moss_voice' else model_key if model_key.startswith('fish_') else 'clone'
                    meta = invoke(folder, {'kind': voice_kind, 'reference': str(folder / actor['voiceReference']), 'referenceText': actor['voiceReferenceText'], 'text': line, 'output': str(folder / name)}, progress)
                    row.update(audio=name, metadata=meta, seconds=meta['seconds'], status='generated')
                except Exception as e: row.update(status='failed', error=str(e)[:400])
                cases.append(row)
                project.setdefault('benchmarks', {})['voice'] = {'run': run, 'cases': cases, 'complete': False}; save(project)
    metric_request = {'references': {a['id']: str(folder / a['voiceReference']) for a in project['actors'] if a.get('voiceReference')}, 'referenceTexts': {a['id']: a['voiceReferenceText'] for a in project['actors'] if a.get('voiceReference')}, 'cases': [{**c, 'path': str(folder / c['audio'])} for c in cases if c.get('audio')], 'output': str(folder / f'voice-compare-{run}-metrics.json')}
    request_file = folder / f'voice-compare-{run}-metric-task.json'; request_file.write_text(json.dumps(metric_request, ensure_ascii=False))
    try:
        progress(0.95, '한국어 대사 인식과 배우별 목소리 특징을 비교합니다.')
        env = {**os.environ, 'HF_HOME': str(ROOT / 'data/models')}; env.pop('PYTORCH_ALLOC_CONF', None); env.pop('PYTORCH_CUDA_ALLOC_CONF', None)
        with (folder / f'voice-compare-{run}-metrics.log').open('w') as log:
            subprocess.run([str(ROOT / '.venv/bin/python'), str(pathlib.Path(__file__).with_name('audio_metrics.py')), '--request', str(request_file)], env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
        metrics = json.loads(pathlib.Path(metric_request['output']).read_text())
        indexed = {c['path']: c for c in metrics['cases']}
        for case in cases:
            if case.get('audio') in indexed:
                values = indexed[case['audio']]
                case.update({k: values[k] for k in ['transcript','koreanCER','normalizedKoreanCER','speakerCosine','otherActorCosine','speakerMargin']})
        result = {'run': run, 'cases': cases, 'metrics': {k: v for k, v in metrics.items() if k != 'cases'}, 'complete': True}
    except Exception as e:
        result = {'run': run, 'cases': cases, 'metricsError': str(e), 'complete': False}
    (folder / f'voice-compare-{run}-report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result
