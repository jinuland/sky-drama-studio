"""Actual shared-input comparisons. Failures stay in the report, never a score."""
import hashlib, json, pathlib, time, uuid
import numpy as np
from PIL import Image, ImageOps, ImageDraw
from .inference import ALL_MODELS

def execution_failure(error, folder, name):
    result={'status':'failed','error':str(error)[:500]}
    log=folder/name.replace('.mp4','.log')
    if log.is_file():
        lines=log.read_text(errors='replace').replace('\r','\n').splitlines()
        if lines:result['error']+='\n'+lines[-1][-700:]
    # Keep a partial generated output even when subsequent validation fails.
    if (folder/name).is_file():result['video']=name
    return result

def compare_images(project, engine, checker, root, progress, save):
    folder = pathlib.Path(root) / project['id']; rows = []
    cases = project['scenes'][:4]
    if not all(a.get('portrait') for a in project['actors']): raise ValueError('비교 전에 배우 기준 사진을 만들어 주세요.')
    run = uuid.uuid4().hex[:8]
    for mi, model in enumerate(['image', 'image21']):
        for si, scene in enumerate(cases):
            start = time.time(); cell = mi * len(cases) + si; total = 2 * len(cases)
            def update(value, message): progress((cell + value) / total, f'{model} / {scene["title"]} / {message}')
            actors = [a for a in project['actors'] if a['id'] in scene['actorIds']]
            refs = {a['id']: Image.open(folder / a['portrait']).convert('RGB') for a in actors}
            row = {'modelKey': model, 'model': ALL_MODELS[model], 'sceneId': scene['id'], 'seed': scene['seed'], 'references': {a['id']: a['referenceHash'] for a in actors}}
            try:
                image = engine.scene(scene, actors, list(refs.values()), scene['seed'], update, model)
                name = f'compare-{run}-{model}-{scene["id"]}.png'; image.save(folder / name)
                check = checker.check(refs, image)
                row.update(image=name, faceCheck=check, width=image.width, height=image.height, status='generated')
            except Exception as e:
                row.update(status='failed', error=str(e)[:500]); engine.clear()
            row['seconds'] = round(time.time() - start, 2); rows.append(row)
            project.setdefault('benchmarks', {})['image'] = {'run': run, 'cases': rows, 'complete': False}; save(project)
    sheet = Image.new('RGB', (4 * 384, 2 * 246), '#151119'); draw = ImageDraw.Draw(sheet)
    for i, row in enumerate(rows):
        x, y = (i % 4) * 384, (i // 4) * 246
        if row.get('image'): sheet.paste(ImageOps.fit(Image.open(folder / row['image']), (384, 216)), (x, y))
        values = ','.join(str(a['cosine']) for a in row.get('faceCheck', {}).get('actors', []))
        draw.text((x + 8, y + 222), row['modelKey'] + ' / ' + row['sceneId'] + ' / ' + (values or row['status']), fill='white')
    name = f'compare-{run}-images.jpg'; sheet.save(folder / name, quality=94)
    result = {'run': run, 'cases': rows, 'contactSheet': name, 'complete': True, 'note': '공통 배우 원본·장면 프롬프트·시드·출력 크기를 사용했습니다. 모델별 공식 샘플링 설정은 다릅니다. 이 4개 장면의 결과이며 보편적 모델 순위가 아닙니다.'}
    (folder / f'compare-{run}-image-report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result

def compare_videos(project, engine, checker, root, progress, save):
    from diffusers.utils import export_to_video
    folder = pathlib.Path(root) / project['id']; run = uuid.uuid4().hex[:8]; rows = []
    previous = project.get('benchmarks', {}).get('video', {}).get('cases', [])
    # One clip per actor, reusing EXACTLY the same input image between models.
    cases = []; actors_seen = set()
    for scene in project['scenes']:
        if scene.get('image') and any(a not in actors_seen for a in scene['actorIds']):
            cases.append(scene); actors_seen.update(scene['actorIds'])
    if len(actors_seen) < len(project['actors']): raise ValueError('두 배우의 장면 이미지가 있어야 영상을 비교할 수 있습니다.')
    for mi, model in enumerate(['video', 'kandinsky6']):
        for si, scene in enumerate(cases):
            start = time.time(); cell = mi * len(cases) + si; total = 2 * len(cases)
            def update(value, message): progress((cell + value) / total, f'{model} / {scene["title"]} / {message}')
            row = {'modelKey': model, 'model': ALL_MODELS[model], 'sceneId': scene['id'], 'inputImage': scene['image'], 'seed': scene['seed'],
                   'inputImageHash': hashlib.sha256((folder/scene['image']).read_bytes()).hexdigest(),
                   'motionPrompt': scene['motionPrompt'], 'camera':scene['camera'], 'castVersion': project['castVersion'],
                   'referenceHashes': {a['id']:a['referenceHash'] for a in project['actors'] if a['id'] in scene['actorIds']}}
            cached = next((c for c in previous if c.get('status') == 'generated' and all(c.get(k) == v for k,v in row.items()) and (folder/c.get('video','')).is_file()),None)
            if cached:
                if not cached.get('sequenceCheck'):
                    update(0.95,'전체 영상 프레임에서 배우 얼굴을 비교합니다.')
                    refs = {a['id']: Image.open(folder / a['portrait']).convert('RGB') for a in project['actors'] if a['id'] in scene['actorIds']}
                    cached['sequenceCheck'] = checker.check_video(refs,folder/cached['video'])
                rows.append(cached)
                project.setdefault('benchmarks', {})['video'] = {'run': run, 'cases': rows, 'complete': False}; save(project)
                continue
            try:
                frames, meta = engine.video(scene, Image.open(folder / scene['image']).convert('RGB'), 'quality', update, model)
                name = f'compare-{run}-{model}-{scene["id"]}.mp4'; export_to_video(frames, str(folder / name), fps=24)
                refs = {a['id']: Image.open(folder / a['portrait']).convert('RGB') for a in project['actors'] if a['id'] in scene['actorIds']}
                samples = []; tiles = []
                for label, index in [('start', 0), ('middle', len(frames)//2), ('end', len(frames)-1)]:
                    f = frames[index]; image = f if isinstance(f, Image.Image) else Image.fromarray((np.clip(f, 0, 1)*255).astype('uint8'))
                    samples.append({'position': label, **checker.check(refs, image)}); tiles.append(ImageOps.fit(image, (384, 216)))
                sheet = Image.new('RGB', (1152, 216))
                for i, tile in enumerate(tiles): sheet.paste(tile, (384*i, 0))
                sheet_name = name.replace('.mp4', '-check.jpg'); sheet.save(folder / sheet_name, quality=94)
                row.update(status='generated', video=name, metadata=meta, samples=samples, contactSheet=sheet_name)
                update(0.95,'전체 영상 프레임에서 배우 얼굴을 비교합니다.')
                row['sequenceCheck'] = checker.check_video(refs,folder/name)
            except Exception as e:
                row.update(status='failed', error=str(e)[:500]); engine.clear()
            row['seconds'] = round(time.time()-start, 2); rows.append(row)
            project.setdefault('benchmarks', {})['video'] = {'run': run, 'cases': rows, 'complete': False}; save(project)
    result = {'run': run, 'cases': rows, 'complete': True, 'note': '같은 시작 이미지를 사용한 배우별 비교. 원본 해상도·샘플링 단계는 각 모델 권장 경로를 사용했습니다. 전체 프레임을 얼굴 검사하고 대표 3장을 표시합니다. 특징 유사도는 동일성을 보장하지 않습니다.'}
    (folder / f'compare-{run}-video-report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result

def compare_h3(project, folder, checker, progress, save):
    import os, subprocess
    from .audio_pipeline import clone_dialogue, design_voices, measure_recordings
    from .lipsync import check_dub
    folder = pathlib.Path(folder); root = pathlib.Path(__file__).resolve().parents[2]
    design_voices(project, folder, progress, save)
    run = uuid.uuid4().hex[:8]; rows = []; seen = set(); scenes = []
    for scene in project['scenes']:
        if scene.get('image') and len(scene['actorIds']) == 1 and scene['actorIds'][0] not in seen:
            scenes.append(scene); seen.add(scene['actorIds'][0])
    if len(seen) != len(project['actors']): raise ValueError('두 배우의 한 화자 장면 이미지가 필요합니다.')
    for index, original in enumerate(scenes):
        scene = dict(original); actor = next(a for a in project['actors'] if a['id'] == scene['actorIds'][0])
        row = {'modelKey':'minimax_h3', 'model':ALL_MODELS['minimax_h3'], 'actorId':actor['id'], 'sceneId':scene['id'], 'inputImage':scene['image'], 'referenceHash':actor['referenceHash']}
        started = time.time(); name = f'compare-{run}-h3-{scene["id"]}.mp4'
        try:
            progress(index/len(scenes), actor['name']+' · H3 음성·배우 참조 영상을 비교합니다.')
            audio, meta = clone_dialogue(project, scene, folder, progress, 'voice_clone')
            row.update(inputSpeech=audio,inputSpeechMeta=meta,inputSpeechCheck=scene.get('voiceCheck'),dialogue=scene['dialogue'])
            prompt = (
                f'subject_definitions: <Subject 1> is the one fictional adult actor from <Picture 1>. '
                f'summary: A single continuous Korean drama shot. '
                f'retention_analysis: Preserve the exact face, hairstyle, age and clothing from <Picture 1>, '
                f'and preserve the location, lighting and composition from <Picture 2>. Only one person is visible. '
                f'detailed_description: {scene["visualPrompt"]} {scene["motionPrompt"]} The same actor speaks in Korean: "{scene["dialogue"]}". '
                f'Match the speech content, voice timbre and timing of <Audio 1> with natural lip movement. '
                f'overall_soundscape: Clearly audible Korean dialogue matching <Audio 1>. No other speakers. '
                f'non_diegetic_music: None.'
            )
            request = {'portrait':str(folder/actor['portrait']), 'image':str(folder/scene['image']), 'audio':str(folder/audio),
                       'prompt':prompt, 'seed':scene['seed'], 'output':str(folder/name), 'steps':31}
            task = folder/name.replace('.mp4','-task.json'); task.write_text(json.dumps(request,ensure_ascii=False))
            env = {**os.environ, 'PYTHONUNBUFFERED':'1'}; env.pop('PYTORCH_ALLOC_CONF',None); env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
            with (folder/name.replace('.mp4','.log')).open('w') as log:
                subprocess.run([str(root/'.venv/bin/python'),str(pathlib.Path(__file__).with_name('minimax_worker.py')),str(task)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=2700)
            refs = {actor['id']:Image.open(folder/actor['portrait']).convert('RGB')}
            check = check_dub(folder/name,refs,checker,folder)
            audio_name=name.replace('.mp4','.wav')
            subprocess.run(['ffmpeg','-y','-i',str(folder/name),'-vn','-ar','16000','-ac','1',str(folder/audio_name)],check=True,capture_output=True,timeout=60)
            row.update(status='generated',video=name,audio=audio_name,text=scene['dialogue'],metadata=json.loads((folder/(name+'.json')).read_text()),faceCheck=check,contactSheet=check['contactSheet'],inputSpeech=audio,inputSpeechCheck=scene.get('voiceCheck'),dialogue=scene['dialogue'])
        except Exception as e: row.update(execution_failure(e,folder,name))
        row['seconds'] = round(time.time()-started,2); rows.append(row)
        project.setdefault('benchmarks',{})['omni'] = {'run':run,'cases':rows,'complete':False}; save(project)
    result = {'run':run,'cases':rows,'complete':True,'note':'H3 Ref2VA는 장면·배우 이미지와 복제 대사 음성을 참조합니다. 첫 프레임을 강제하는 I2V와 조건 방식이 다릅니다. 음성 정확도와 화자 유지는 별도 검사해야 합니다.'}
    try:
        metrics=measure_recordings(project,folder,rows,f'compare-{run}-h3')
        by_audio={c['path']:c for c in metrics['cases']}
        for row in rows:
            if row.get('audio') in by_audio:
                values=by_audio[row['audio']]
                row.update({k:values[k] for k in ['transcript','koreanCER','normalizedKoreanCER','speakerCosine','otherActorCosine','speakerMargin']})
        result['metrics']={k:v for k,v in metrics.items() if k!='cases'}
    except Exception as e: result.update(metricsError=str(e),complete=False)
    (folder/f'compare-{run}-h3-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result

def compare_anyid(project, folder, checker, progress, save):
    import os,subprocess
    from .lipsync import check_dub
    root=pathlib.Path(__file__).resolve().parents[2];folder=pathlib.Path(folder)
    scenes=[];seen=set();rows=[];run=uuid.uuid4().hex[:8]
    for scene in project['scenes']:
        if scene.get('image') and len(scene['actorIds'])==1 and scene['actorIds'][0] not in seen:
            scenes.append(scene);seen.add(scene['actorIds'][0])
    if len(seen)!=len(project['actors']):raise ValueError('두 배우의 단독 장면 이미지가 필요합니다.')
    for index,scene in enumerate(scenes):
        actor=next(a for a in project['actors']if a['id']==scene['actorIds'][0]);started=time.time()
        row={'modelKey':'anyid','model':ALL_MODELS['anyid'],'sceneId':scene['id'],'actorId':actor['id'],'inputImage':scene['image'],'seed':scene['seed'],'castVersion':project['castVersion']}
        name=f'compare-{run}-anyid-{scene["id"]}.mp4'
        try:
            progress(index/len(scenes),actor['name']+' · 장면과 배우 사진을 함께 참조합니다.')
            prompt=f'Based on the primary scene reference, animate the same single adult actor. Use the auxiliary casting photo to preserve exact facial identity, age, hair and clothing. Setting and shot: {scene["visualPrompt"]} Motion: {scene["motionPrompt"]} Locked camera, one person only, no cuts, no collage, no change of location.'
            row.update(prompt=prompt,scenePrompt=scene['visualPrompt'],motionPrompt=scene['motionPrompt'],inputImageHash=hashlib.sha256((folder/scene['image']).read_bytes()).hexdigest())
            request={'portrait':str(folder/actor['portrait']),'image':str(folder/scene['image']),'prompt':prompt,'output':str(folder/name),'seed':scene['seed'],'steps':50}
            task=folder/name.replace('.mp4','-task.json');task.write_text(json.dumps(request,ensure_ascii=False))
            env={**os.environ,'PYTHONUNBUFFERED':'1'};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
            with (folder/name.replace('.mp4','.log')).open('w')as log:
                subprocess.run([str(root/'anyid-env/bin/python'),str(pathlib.Path(__file__).with_name('anyid_worker.py')),str(task)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=2700)
            progress((index+.9)/len(scenes),'전체 프레임에서 배우 얼굴을 검사합니다.')
            check=check_dub(folder/name,{actor['id']:Image.open(folder/actor['portrait']).convert('RGB')},checker,folder,require_audio=False)
            row.update(status='generated',video=name,metadata=json.loads((folder/(name+'.json')).read_text()),faceCheck=check,contactSheet=check['contactSheet'])
        except Exception as error:row.update(execution_failure(error,folder,name))
        row['seconds']=round(time.time()-started,2);rows.append(row)
        project.setdefault('benchmarks',{})['anyid']={'run':run,'cases':rows,'complete':False};save(project)
    result={'run':run,'cases':rows,'complete':True,'note':'공식 AnyID 다중 참조 생성 경로의 프리뷰 모델 평가입니다. 장면을 주 참조, 배우 기준 사진을 보조 참조로 사용합니다. 50단계·SDPA 길이 보존 어댑터를 사용하며 잠긴 첫 프레임 I2V와 조건 방식이 다릅니다.'}
    (folder/f'compare-{run}-anyid-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result

def compare_lipsync(project,folder,progress):
    """Same speech on unedited video vs actual mouth-edited result, official SyncNet."""
    import os,subprocess
    root=pathlib.Path(__file__).resolve().parents[2];folder=pathlib.Path(folder);run=uuid.uuid4().hex[:8];cases=[]
    completed=[scene for scene in project['scenes']if scene.get('dubbedVideo')]
    completed.extend(scene for alternative in project.get('evaluationAlternatives',[])for scene in alternative.get('scenes',[])if scene.get('dubbedVideo'))
    if not completed:raise ValueError('측정할 대사·입 모양 영상을 먼저 완성해 주세요.')
    for scene in completed:
        if scene.get('videoMeta',{}).get('nativeAudio'):
            cases.append({'sceneId':scene['id'],'phase':'native','video':str(folder/scene['dubbedVideo'])})
            continue
        baseline=f'compare-{run}-sync-before-{scene["id"]}.mp4'
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/scene['video']),'-i',str(folder/scene['voiceAudio']),
                        '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-ar','48000','-shortest','-movflags','+faststart',str(folder/baseline)],check=True,capture_output=True,timeout=60)
        cases.extend([{'sceneId':scene['id'],'phase':'before','video':str(folder/baseline)},
                      {'sceneId':scene['id'],'phase':'after','video':str(folder/scene['dubbedVideo'])}])
    existing={case['video']for case in cases}
    for row in project.get('benchmarks',{}).get('omni',{}).get('cases',[]):
        path=str(folder/row['video'])if row.get('video')else None
        if row.get('status')=='generated'and path not in existing:
            cases.append({'sceneId':row['sceneId'],'phase':'native','video':path})
            existing.add(path)
    progress(.1,'동일한 배우 대사로 입 모양 편집 전후의 동기화를 측정합니다.')
    task=folder/f'compare-{run}-sync-task.json';output=folder/f'compare-{run}-sync-metrics.json'
    task.write_text(json.dumps({'cases':cases,'temporary':str(folder/f'sync-evaluation-{run}'),'output':str(output)}))
    env={**os.environ,'PYTHONUNBUFFERED':'1'};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
    with (folder/f'compare-{run}-sync.log').open('w')as log:
        subprocess.run([str(root/'lipsync-env/bin/python'),str(pathlib.Path(__file__).with_name('sync_metrics_worker.py')),str(task)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
    result=json.loads(output.read_text());result.update(run=run,complete=True)
    for row in result['cases']:row['video']=pathlib.Path(row['video']).name
    result['note']='편집 전후는 같은 복제 대사를 넣은 원본 영상과 실제 LatentSync 결과입니다. 동시 생성 행은 H3가 생성한 원래 영상·음성을 그대로 측정하며 편집 전후 쌍이 아닙니다. SyncNet은 한국어 음소 정합·자연스러움이나 동일 배우를 보장하지 않습니다.'
    (folder/f'compare-{run}-lipsync-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result

def complete_fallback(project,folder,checker,progress,save):
    """Finish the saved modular comparison for both actors without replacing H3."""
    import copy,subprocess
    from .audio_pipeline import clone_dialogue,measure_recordings,dialogue_text
    from .lipsync import dub_video,check_dub
    from .voice_quality import voice_quality_check
    alternatives=project.get('evaluationAlternatives',[])
    if not alternatives:raise ValueError('보관한 별도 음성·립싱크 비교 영상이 필요합니다.')
    scenes=alternatives[0]['scenes'];run=uuid.uuid4().hex[:8]
    for index,original in enumerate(scenes):
        scene=copy.deepcopy(original)
        current=next(s for s in project['scenes']if s['id']==scene['id'])
        if scene['castVersion']!=project['castVersion']or scene['image']!=current['image']:raise ValueError('비교 영상의 배우·장면 참조가 바뀌었습니다.')
        actors=[a for a in project['actors']if a['id']in scene['actorIds']]
        if scene.get('dubbedVideo'):
            if len(actors)!=1 or scene.get('voiceMeta',{}).get('referenceHash')!=actors[0].get('voiceReferenceHash'):raise ValueError('보관한 비교 음성의 배우 참조가 바뀌었습니다.')
            continue
        refs={a['id']:Image.open(folder/a['portrait']).convert('RGB')for a in actors}
        def phase(value,message):progress((index+value)/len(scenes),message)
        phase(0,actors[0]['name']+' · 보관한 Kandinsky 영상에 Fish S2 대사와 입 모양을 생성합니다.')
        audio,meta=clone_dialogue(project,scene,folder,phase,'fish_s2')
        phase(.35,'비교 영상의 입 모양을 같은 복제 대사에 맞춥니다.')
        video,dub_meta=dub_video(scene,folder,phase)
        phase(.85,'비교 영상의 전체 프레임과 실제 AAC 음성을 검사합니다.')
        check=check_dub(folder/video,refs,checker,folder)
        speech=video.replace('.mp4','-speech.wav')
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/video),'-vn','-ar','16000','-ac','1',str(folder/speech)],check=True,capture_output=True,timeout=60)
        row=measure_recordings(project,folder,[{'actorId':actors[0]['id'],'audio':speech,'text':dialogue_text(scene),'speakerDuration':meta['speakerWindowSeconds']}],video.removesuffix('.mp4')+'-speech')['cases'][0]
        scene.update(dubbedVideo=video,dubMeta=dub_meta,dubCheck=check,dubVoiceAudio=speech,dubVoiceCheck=voice_quality_check(row),status='dubbed')
        scenes[index]=scene;save(project)
    result={'run':run,'complete':True,'cases':[{'sceneId':s['id'],'video':s['dubbedVideo'],'voiceAudio':s['voiceAudio'],'faceCheck':s['dubCheck'],'voiceCheck':s['voiceCheck'],'dubVoiceCheck':s['dubVoiceCheck']}for s in scenes],
        'note':'같은 배우·시연 장면의 Kandinsky 원본에 Fish S2-Pro와 LatentSync를 적용한 실제 두 배우 비교입니다. 주 시연의 H3 파일은 바꾸지 않았습니다.'}
    (folder/f'compare-{run}-fallback-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return result
