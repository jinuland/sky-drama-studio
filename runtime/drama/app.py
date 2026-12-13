"""SCENE: durable, image-conditioned open-weight drama demo on one isolated GPU."""
import asyncio, hashlib, io, json, logging, os, pathlib, re, secrets, subprocess, threading, time, uuid
from urllib.parse import unquote
from contextlib import asynccontextmanager
from PIL import Image, ImageOps
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, RedirectResponse
from .accounts import Accounts, SESSION_SECONDS
from .project_locks import ProjectLocks
from .episodes import create_episode, preserve_episode_cast
from .bedrock_planner import spec as bedrock_spec
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Literal
from .store import Store, invalidate_cast, invalidate_scene, invalidate_dub, invalidate_voice
from .inference import Inference, MODELS, CANDIDATES, ALL_MODELS, SELECTION, ACTIVE_MODELS
from .identity import FaceChecker
from .characters import is_human, can_speak, with_character_review, candidate_records
from .direction import direction_fingerprint, DIRECTION_FIELDS
from .continuity import apply_last_frame, stale_continuity
from .story_contract import story_context, preserve_framing
from .prompting import image_prompt, video_prompt

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = pathlib.Path(os.environ.get('SCENE_DATA', ROOT / '.runtime/drama-data'))
store = Store(DATA)
ProjectLocks(store)
engine = Inference(); checker = FaceChecker()
log = logging.getLogger('scene')
stop = threading.Event(); runtime = {'working': None, 'lastError': None}
PUBLIC = ROOT / 'public/drama'
PUBLIC.mkdir(parents=True, exist_ok=True)
ORIGIN = os.environ.get('SCENE_PUBLIC_ORIGIN', '')
SECRET = os.environ.get('SCENE_ORIGIN_SECRET', '')
COOKIE = 'scene_session'
# Temporary shared demo is explicitly enabled at deployment; preserve owner data for later login.
ACCESS_MODE = os.environ.get('SCENE_ACCESS_MODE', 'private')
if ACCESS_MODE not in ('private', 'shared', 'account'): raise ValueError('Invalid SCENE_ACCESS_MODE')
AUTH_COOKIE='scene_auth'



def media(project, name): return DATA / project / name
def load_image(project, name): return Image.open(media(project, name)).convert('RGB')
def actor_refs(project, scene):
    actors = [a for a in project['actors'] if a['id'] in scene['actorIds']]
    return actors, {a['id']: load_image(project['id'], a['portrait']) for a in actors}

def backup(project, files):
    with store.resource_lock(project['id']):
        try:store.get(project['id'])
        except KeyError:return
        _backup(project,files)

def _backup(project, files):
    bucket = os.environ.get('SCENE_BUCKET')
    if not bucket: return
    try:
        import boto3
        client = boto3.client('s3')
        from concurrent.futures import ThreadPoolExecutor
        def upload(name):client.upload_file(str(media(project['id'], name)),bucket,f'artifacts/{project["id"]}/{name}')
        with ThreadPoolExecutor(max_workers=min(4,len(files)or 1))as pool:list(pool.map(upload,files))
        client.put_object(Bucket=bucket, Key=f'artifacts/{project["id"]}/project.json', Body=json.dumps(project, ensure_ascii=False).encode(), ContentType='application/json')
    except Exception:
        log.exception('Artifact backup failed')
        store.update(project['id'], lambda p: p.update(backupWarning='S3 백업을 확인해야 합니다. EC2 원본은 보관되어 있습니다.'))

def progress_for(job, start=0, span=1):
    def progress(value, message):
        store.job_update(job['id'], progress=round(min(0.99, job.get('progressOffset',0)+job.get('progressScale',1)*(start + span * value)), 3), message=message)
    return progress

def checked(references, image):
    try: return checker.check(references, image)
    except Exception as e:
        log.exception('Face check failed')
        return {'status': 'review', 'actors': [], 'error': '얼굴 비교를 완료하지 못했습니다.', 'method': 'FaceNet/VGGFace2 cosine'}

def score(check): return (10 if check.get('status') == 'matched' else 0) + sum(a.get('cosine') or 0 for a in check.get('actors', []))

def run_job(job):
    key = job['project']; project = store.get(key); kind = job['kind']
    started = time.time()
    if kind in ('video', 'dub', 'export'):
        targets = [s for s in project['scenes'] if not job.get('target') or s['id']==job['target']]
        if any(stale_continuity(project,s) for s in targets): raise ValueError('이전 영상이 바뀐 연결 장면이 있습니다. 이전 장면에서 다시 이어가 주세요.')
    if kind == 'produce':
        steps=[('cast',{}),('voices',{}),('storyboard',{'imageModel':SELECTION['image']})]
        for index,(task,opts)in enumerate(steps):
            p=store.get(key)
            needed=any(not a.get('portrait')for a in p['actors'])if task=='cast'else any(can_speak(a)and not a.get('voiceReference')for a in p['actors'])if task=='voices'else any(not x.get('image')for x in p['scenes'])
            if needed:run_job({**job,'kind':task,'nested':True,'progressOffset':index/5,'progressScale':1/5,'options':{**job.get('options',{}),**opts}})
        p=store.get(key)
        if any(not x.get('video')for x in p['scenes']):
            from .conversation import resolve_video_route
            routes={x['id']:resolve_video_route(p,x,job['options'].get('videoModel','auto'),fast_h3_status()['ready'])for x in p['scenes']if not x.get('video')}
            run_job({**job,'kind':'video','nested':True,'progressOffset':.6,'progressScale':.2,'options':{**job.get('options',{}),'videoModel':job['options'].get('videoModel','auto'),'sceneRoutes':routes,'acceptReview':True}})
        for shot in store.get(key)['scenes']:
            if shot.get('dialogue')and not shot.get('dubbedVideo'):
                run_job({**job,'kind':'video','target':shot['id'],'nested':True,'progressOffset':.6,'progressScale':.2,'options':{**job.get('options',{}),'videoModel':'auto','sceneRoutes':{shot['id']:'fasth3'},'acceptReview':True}})
        run_job({**job,'kind':'export','nested':True,'progressOffset':.8,'progressScale':.2,'options':{**job.get('options',{}),'acceptReview':True,'automaticDraft':True}})
        p=store.get(key);p['export']['isDraft']=True;p['status']='review_ready';store.put(p);backup(p,[])
    elif kind == 'world_proposal':
        from .series_bible import propose
        root=propose(store,store.get(job['options'].get('episodeProjectId',key)),job['options']['conversationId'],progress_for(job));backup(root,[])
    elif kind == 'plan':
        store.update(key, lambda p: p.update(status='planning'))
        planner_kind = job.get('options',{}).get('plannerModel',SELECTION['planner'])
        scenario=project['scenario']+'\n목표 러닝타임: '+str(project.get('targetDuration',20))+'초. 약 '+str(max(1,round(project.get('targetDuration',20)/12)))+'개 샷은 출발점입니다. 공간·행동·단서·반응·대사 기능에 맞춰 개수와 편집 길이를 정하고, 편집 길이 합계가 목표 러닝타임에 맞도록 하세요.'
        from .series_bible import planning_context
        scenario+=planning_context(store,project)
        from .story_contract import expansion_instructions
        scenario+='\n'+expansion_instructions(project.get('storyMode','expand'))
        if project.get('episodeContext'):scenario+='\n이전 회차와 고정 배우 기준(이름·ID·외형·목소리와 마지막 상태를 보존하고 새 인물도 허용):'+json.dumps(project['episodeContext'],ensure_ascii=False)
        if project.get('shootingContext'):scenario+='\n촬영 수정본입니다. 아래 원본의 사건·인물·대사는 보존하면서 공간 도입·행동·인서트·반응을 설계하세요. 기존 구도 반복은 개선할 수 있습니다:'+json.dumps(project['shootingContext'],ensure_ascii=False)
        if planner_kind.startswith('bedrock_'):
            from .bedrock_planner import plan as cloud_plan
            plan=cloud_plan(scenario,project['genre'],DATA/key,progress_for(job),planner_kind,diagnostic_context={'projectId':key,'jobId':job['id']},target_duration=project.get('targetDuration',20))
        else:plan=engine.plan(scenario, project['genre'], progress_for(job),planner_kind,diagnostic_context={'projectId':key,'jobId':job['id']})
        if project.get('episodeContext')or project.get('shootingContext')or project.get('seriesBible'):plan=preserve_episode_cast(plan,project)
        from .cinematography import coverage_review
        review=coverage_review(plan);plan.setdefault('warnings',[]).extend(review['warnings'])
        project['coverageReview']=review
        for shot in plan['scenes']:
            shot['aspectRatio']=project.get('aspectRatio','16:9')
            if project.get('visualStyle'):shot['visualStyle']=project['visualStyle']
        # Keep model output in a bounded, known project structure.
        store.update(key, lambda p: p.update(title=str(plan.get('title', '새로운 이야기')), synopsis=str(plan.get('synopsis', '')), storyWarnings=plan.get('warnings',[]), actors=plan['actors'], scenes=plan['scenes'], status='planned', castLocked=False, planner=(bedrock_spec(planner_kind)if planner_kind.startswith('bedrock_')else ALL_MODELS[planner_kind]),plannerAudit=plan.get('plannerAudit'),coverageReview=review))
    elif kind == 'direction':
        from .series_bible import planning_context
        scene = next(s for s in project['scenes'] if s['id']==job['target'])
        result = engine.direct(scene,project['actors'],job['options']['instruction'],progress_for(job),SELECTION['planner'],story_context={**story_context(project),"seriesBible":planning_context(store,project)})
        result=preserve_framing(result,scene)
        scene['directionProposal'] = {**result,'id':uuid.uuid4().hex,'basedOn':direction_fingerprint(project,scene),'instruction':job['options']['instruction'],'model':ALL_MODELS[SELECTION['planner']],'createdAt':time.time()}
        store.put(project); backup(project, [])
    elif kind == 'character':
        actor = next(a for a in project['actors'] if a['id'] == job['target'])
        options = job['options']
        candidate = {**actor, 'visualPrompt': options['visualPrompt'], 'description': options['description'], 'seed': options['seed']}
        progress = progress_for(job)
        progress(0, actor['name'] + ' 새 캐릭터 후보를 생성합니다. 현재 선택과 장면은 유지합니다.')
        image = engine.portrait(candidate, progress)
        name = f'{actor["id"]}-candidate-{uuid.uuid4().hex[:12]}.png'
        image.save(media(key, name))
        faces = checker.embeddings(image) if is_human(actor) else None
        record = {k: candidate[k] for k in ('visualPrompt', 'description', 'seed')}
        record.update(portrait=name, portraitModel=MODELS['portrait'], referenceHash=hashlib.sha256(media(key, name).read_bytes()).hexdigest(), createdAt=time.time(), selectable=faces is None or len(faces)==1, faceValidation={'status': 'not_applicable' if faces is None else 'matched' if len(faces)==1 else 'review', 'detectedFaces': None if faces is None else len(faces)})
        actor['candidates'] = candidate_records(actor) + [record]
        store.put(project); backup(project, [name])
    elif kind == 'continuity_check':
        from .shot_repair import review
        scene=next(s for s in project['scenes']if s['id']==job['target'])
        result,files=review(project,scene,DATA/key,progress_for(job));scene['continuityReview']=result;store.put(project);backup(project,files)
    elif kind == 'image_repair':
        from .shot_repair import generate_repair
        scene=next(s for s in project['scenes']if s['id']==job['target']);actors,refs=actor_refs(project,scene)
        generate_repair(project,scene,DATA/key,engine,actors,refs,checked,job['options'],progress_for(job),store.put,backup)
    elif kind == 'image_candidates':
        from .image_candidates import generate_candidates
        scene = next(s for s in project['scenes'] if s['id']==job['target'])
        actors, refs = actor_refs(project,scene)
        if any(not a.get('portrait') for a in actors): raise ValueError('배우 기준 이미지를 먼저 만들어 주세요.')
        human_refs = {a['id']:refs[a['id']] for a in actors if is_human(a)}
        model_key = job['options'].get('imageModel','image')
        generate_candidates(project,scene,DATA/key,engine,actors,refs,human_refs,checked,
            model_key,ALL_MODELS[model_key],job['options'].get('candidateCount',4),progress_for(job),store.put,backup)
    elif kind in ['cast', 'storyboard', 'image']:
        store.update(key, lambda p: p.update(status='imaging'))
        project = store.get(key)
        missing = [a for a in project['actors'] if not a.get('portrait')]
        if kind == 'image' and missing: raise ValueError('배우 기준 이미지를 먼저 생성해 주세요.')
        total = len(missing) + (0 if kind == 'cast' else 1 if kind == 'image' else len([s for s in project['scenes'] if not s.get('image')]))
        done = 0
        for actor in missing:
            progress = progress_for(job, done / max(total, 1), 1 / max(total, 1))
            progress(0, actor['name'] + ' 배우 기준 이미지를 생성합니다.')
            portrait = engine.portrait(actor, progress)
            name = f'{actor["id"]}-cast{project["castVersion"]}-{uuid.uuid4().hex[:8]}.png'
            portrait.save(media(key, name))
            actor.update(portrait=name, portraitModel=MODELS['portrait'], referenceHash=hashlib.sha256(media(key, name).read_bytes()).hexdigest())
            store.put(project); backup(project, [name]); done += 1
        # A reference with two faces cannot reliably anchor one actor.
        for actor in project['actors']:
            if not is_human(actor): continue
            faces = checker.embeddings(load_image(key, actor['portrait']))
            if len(faces) != 1: raise ValueError(actor['name'] + ' 기준 이미지에서 얼굴 1개를 확인하지 못했습니다. 정면 사진으로 교체해 주세요.')
        if kind != 'cast': project['castLocked'] = True
        store.put(project)
        scenes = [] if kind == 'cast' else [s for s in project['scenes'] if s['id'] == job['target']] if kind == 'image' else [s for s in project['scenes'] if not s.get('image')]
        image_kind = job.get('options', {}).get('imageModel', 'image')
        for scene in scenes:
            scene['status'] = 'imaging'; store.put(project)
            progress = progress_for(job, done / max(total, 1), 1 / max(total, 1))
            actors, refs = actor_refs(project, scene)
            human_refs = {a['id']: refs[a['id']] for a in actors if is_human(a)}
            progress(0, scene['title'] + ' · 고정 배우 참조로 장면을 생성합니다.')
            image_started = time.time()
            chosen_seed = scene['seed']
            image = engine.scene(scene, actors, list(refs.values()), chosen_seed, progress, image_kind)
            human_check = checked(human_refs, image)
            check = with_character_review(human_check, actors)
            attempts = 1
            if human_refs and human_check['status'] != 'matched' and job.get('options', {}).get('retryIdentity', True):
                progress(0.3, '배우 얼굴을 다시 확인하며 한 번 더 생성합니다.')
                candidate = engine.scene(scene, actors, list(refs.values()), scene['seed'] + 1, progress, image_kind)
                candidate_check = with_character_review(checked(human_refs, candidate), actors); attempts += 1
                if score(candidate_check) > score(check):
                    image, check = candidate, candidate_check
                    chosen_seed = scene['seed'] + 1
            name = f'{scene["id"]}-image-{uuid.uuid4().hex[:8]}.png'; image.save(media(key, name))
            scene.pop('continuity',None)
            scene.update(image=name, imageCheck=check, castVersion=project['castVersion'], status='image_ready', imageMeta={'model': ALL_MODELS[image_kind], 'castVersion': project['castVersion'], 'references': {a['id']: a['referenceHash'] for a in actors}, 'direction':{k:scene.get(k)for k in DIRECTION_FIELDS}, 'seed': chosen_seed, 'attempts': attempts, 'promptAudit':image_prompt(scene,actors), 'seconds': round(time.time() - image_started, 2)})
            scene.pop('video', None); scene.pop('videoCheck', None); project.pop('export', None)
            invalidate_dub(scene)
            store.put(project); backup(project, [name]); done += 1
        project['status'] = 'cast_ready' if kind == 'cast' else 'storyboard'; store.put(project)
    elif kind == 'animation':
        from .fasth3 import animate_references
        scene=next(s for s in project['scenes']if s['id']==job['target'])
        animate_references(project,scene,DATA/key,engine,progress_for(job),store.put)
        backup(project,[a['portrait']for a in project['actors']]+[scene['image']])
    elif kind == 'quality_image_case':
        from .quality_image import run_image_case
        scene=next(s for s in project['scenes']if s['id']==job['target'])
        files=run_image_case(project,scene,job['options']['modelKey'],DATA/key,checker,progress_for(job),store.put)
        backup(project,files)
    elif kind == 'quality_verify_dialogue':
        from .conversation_audio import measure_conversation
        scene=next(s for s in project['scenes']if s['id']==job['target'])
        scene['dubVoiceCheck']=measure_conversation(project,scene,DATA/key,scene['dubVoiceAudio'],scene['voiceMeta']['turns'],scene['id']+'-whole-recheck-'+uuid.uuid4().hex[:8])
        store.put(project);backup(project,[])
    elif kind == 'quality_voice_case':
        from .quality_voice import run_voice_case
        scene=next(s for s in project['scenes']if s['id']==job['target'])
        files=run_voice_case(project,scene,job['options']['modelKey'],DATA/key,progress_for(job),store.put)
        backup(project,files)
    elif kind == 'quality_case':
        from .quality_benchmark import run_case
        scene=next(s for s in project['scenes']if s['id']==job['target'])
        files=run_case(project,scene,job['options']['modelKey'],DATA/key,checker,progress_for(job),store.put)
        backup(project,files)
    elif kind == 'video':
        project['status'] = 'animating'; store.put(project)
        scenes = [s for s in project['scenes'] if s['id'] == job['target']] if job['target'] else [s for s in project['scenes'] if not s.get('video')]
        from diffusers.utils import export_to_video
        from PIL import ImageDraw
        for i, scene in enumerate(scenes):
            if not scene.get('image') or scene.get('castVersion') != project['castVersion']: raise ValueError('현재 배우를 참조한 장면 이미지를 먼저 만들어 주세요.')
            if scene.get('imageCheck', {}).get('status') != 'matched' and not job['options'].get('acceptReview'): raise ValueError('배우 얼굴 검토가 필요한 장면입니다. 이미지를 확인한 뒤 다시 생성해 주세요.')
            scene['status'] = 'animating'; store.put(project)
            video_model=job['options'].get('sceneRoutes',{}).get(scene['id'],job['options'].get('videoModel','video'))
            if video_model in ('video','kandinsky6') and float(scene.get('generationDuration',scene.get('editDuration',5)))>5.2:raise ValueError('긴 장면은 H3 또는 FastH3를 선택해 주세요. 이 I2V 경로는 약 5초 원본입니다.')
            if video_model=='minimax_h3':
                from .native import native_scene
                engine.clear()
                files=native_scene(project,scene,DATA/key,checker,progress_for(job,i/len(scenes),1/len(scenes)),store.put)
                backup(project,files)
                continue
            if video_model=='fasth3':
                from .fasth3 import native_scene
                project['productionVoiceModel']=job['options'].get('voiceModel') or SELECTION['voice']
                store.put(project)
                engine.clear()
                if job['options'].get('videoModel')=='singularity_v2':scene['nativeVoiceReferenceMode']=job['options'].get('voiceConditioning','dialogue')
                files=native_scene(project,scene,DATA/key,checker,progress_for(job,i/len(scenes),1/len(scenes)),store.put,audio_mode=job['options'].get('dialogueAudioMode','native'),model_key='singularity_v2'if job['options'].get('videoModel')=='singularity_v2'else'fasth3')
                backup(project,files)
                continue
            start = time.time()
            frames, meta = engine.video(scene, load_image(key, scene['image']), job['options'].get('mode', 'quality'), progress_for(job, i / len(scenes), 1 / len(scenes)), video_model)
            name = f'{scene["id"]}-video-{uuid.uuid4().hex[:8]}.mp4'
            export_to_video(frames, str(media(key, name)), fps=24, quality=8)
            actors, refs = actor_refs(project, scene)
            refs = {a['id']:refs[a['id']] for a in actors if is_human(a)}
            samples = []; tiles = []; sample_names = []
            for label, index in [('start', 0), ('middle', len(frames) // 2), ('end', len(frames) - 1)]:
                import numpy as np
                array = frames[index]
                frame = Image.fromarray((np.clip(array, 0, 1) * 255).astype('uint8')) if not isinstance(array, Image.Image) else array
                frame_name = name.replace('.mp4', f'-{label}.jpg'); frame.save(media(key, frame_name), quality=92)
                result = checked(refs, frame); result.update(position=label, frame=index, image=frame_name); samples.append(result); sample_names.append(frame_name)
                tile = ImageOps.fit(frame, (448, 252)); ImageDraw.Draw(tile).text((12, 12), label.upper(), fill='white', stroke_width=2, stroke_fill='black'); tiles.append(tile)
            sheet = Image.new('RGB', (1344, 252))
            for n, tile in enumerate(tiles): sheet.paste(tile, (448 * n, 0))
            sheet_name = name.replace('.mp4', '-check.jpg'); sheet.save(media(key, sheet_name), quality=94)
            progress_for(job)(0.95, '전체 영상 프레임에서 배우 얼굴을 검사합니다.')
            sequence = checker.check_video(refs, media(key, name))
            check = with_character_review({'status': sequence['status'], 'sequence': sequence, 'samples': samples, 'contactSheet': sheet_name, 'note': '전체 디코딩 프레임에서 사람 배우를 검사하고 대표 3장을 표시합니다. 비인간 외형은 직접 검토해야 합니다.'},actors)
            meta.update(seconds=round(time.time() - start, 2), referenceHashes={a['id']: a['referenceHash'] for a in project['actors'] if a['id'] in scene['actorIds']})
            scene.update(video=name, videoCheck=check, videoMeta=meta, duration=len(frames) / 24, status='video_ready')
            invalidate_dub(scene)
            project.pop('export', None); store.put(project); backup(project, [name, sheet_name, *sample_names])
        project['status'] = 'dubbed'if all(s.get('dubbedVideo')for s in project['scenes'])else'video_ready'; store.put(project)
    elif kind == 'upscale':
        from .upscale import upscale_video
        from .lipsync import check_dub
        engine.clear()
        scenes=[s for s in project['scenes'] if s['id']==job['target']] if job['target'] else [s for s in project['scenes'] if s.get('favorite') and not s.get('upscaledVideo')]
        if not scenes:raise ValueError('마음에 드는 장면을 선택해 주세요.')
        for index,scene in enumerate(scenes):
            progress=progress_for(job,index/len(scenes),1/len(scenes))
            name,meta=upscale_video(scene,DATA/key,job['options'].get('upscaleScale',2),progress)
            actors,refs=actor_refs(project,scene)
            refs={a['id']:refs[a['id']]for a in actors if is_human(a)}
            progress(.9,'고해상도 결과 전체 프레임에서 배우 얼굴을 다시 검사합니다.')
            check=with_character_review(check_dub(DATA/key/name,refs,checker,DATA/key,require_audio=bool(scene.get('dubbedVideo'))),actors)
            scene.update(upscaledVideo=name,upscaleMeta=meta,upscaleCheck=check)
            store.put(project);backup(project,[name,name+'.json',check['contactSheet']])
    elif kind == 'export':
        scenes = project['scenes']
        if not scenes or any(not s.get('video') for s in scenes): raise ValueError('모든 장면의 영상을 먼저 만들어 주세요.')
        silent = job['options'].get('silent', False)
        if not silent and any(s.get('dialogue') and not s.get('dubbedVideo') for s in scenes): raise ValueError('모든 장면의 대사와 입 모양을 먼저 생성해 주세요.')
        needs_review=any(s.get('videoCheck' if silent else 'dubCheck',{}).get('status')!='matched' or (not silent and s.get('dialogue') and (s.get('voiceCheck',{}).get('status')!='matched' or s.get('dubVoiceCheck',{}).get('status')!='matched')) for s in scenes)
        if needs_review and not job['options'].get('acceptReview'):raise ValueError('배우 얼굴 또는 대사·목소리 검토가 필요한 결과를 확인해 주세요.')
        from .assembly import assemble
        folder=DATA/key
        assembled=assemble(project,folder,silent,progress_for(job))
        assembled['isDraft']=bool(job['options'].get('automaticDraft'))
        name=assembled['video'];subtitle=folder/assembled['subtitles'];stamp=uuid.uuid4().hex[:8]
        offset=assembled['duration'];width=assembled['width'];height=assembled['height']
        report = f'report-{stamp}.json'
        (folder / report).write_text(json.dumps({'title': project['title'], 'configuredModels': ACTIVE_MODELS, 'planner':project.get('planner'), 'editorialReview':project.get('editorialReview'), 'evaluations':project.get('benchmarks',{}), 'evaluationHistory':project.get('evaluationHistory',[]), 'castVersion': project['castVersion'], 'actors': [{k: a.get(k) for k in ['id', 'name', 'portrait', 'portraitModel', 'referenceHash', 'voiceReference', 'voiceReferenceHash', 'voiceReferenceText', 'voiceVersion', 'voiceModel']} for a in project['actors']], 'scenes': [{k: s.get(k) for k in ['id', 'title', 'imageMeta', 'videoMeta', 'imageCheck', 'videoCheck', 'voiceMeta', 'voiceCheck', 'dubMeta', 'dubCheck', 'dubVoiceAudio', 'dubVoiceCheck']} for s in scenes], 'silent': silent, 'reviewOverrideAccepted': bool(job['options'].get('acceptReview')and not job['options'].get('automaticDraft')), 'automaticDraftNeedsHumanReview':bool(job['options'].get('automaticDraft')), 'createdAt': time.time()}, ensure_ascii=False, indent=2))
        if project.get('export'):project.setdefault('exportHistory',[]).append(project['export'])
        project.update(export={**assembled,'report':report}, status='complete'); store.put(project); backup(project, [name, subtitle.name, assembled['captionSource'], report,*assembled.get('safetyFiles',[])])
    elif kind == 'benchmark':
        from .benchmark import compare_images, compare_videos
        task = job['options'].get('task', 'image')
        previous=project.get('benchmarks',{}).get(task)
        if previous and previous.get('complete'):
            project.setdefault('evaluationHistory',[]).append({'task':task,'report':json.loads(json.dumps(previous))})
        if task == 'image':
            results = compare_images(project, engine, checker, DATA, progress_for(job), lambda p: store.put(p))
        elif task == 'video':
            results = compare_videos(project, engine, checker, DATA, progress_for(job), lambda p: store.put(p))
        elif task == 'voice':
            from .audio_pipeline import compare_voices
            engine.clear()
            results = compare_voices(project, DATA / key, progress_for(job), lambda p: store.put(p))
        elif task == 'planner':
            from .evaluate_planners import compare_planners
            def save_report(report):
                project.setdefault('benchmarks', {})['planner'] = report; store.put(project)
            results = compare_planners(DATA/key/'planner-evaluation', progress_for(job), save_report, suite=job['options'].get('suite','baseline'))
        elif task == 'omni':
            from .benchmark import compare_h3
            results = compare_h3(project, DATA/key, checker, progress_for(job), store.put)
        elif task == 'anyid':
            from .benchmark import compare_anyid
            results=compare_anyid(project,DATA/key,checker,progress_for(job),store.put)
        elif task == 'lipsync':
            from .benchmark import compare_lipsync
            engine.clear()
            results=compare_lipsync(project,DATA/key,progress_for(job))
        elif task == 'fallback':
            from .benchmark import complete_fallback
            engine.clear()
            results=complete_fallback(project,DATA/key,checker,progress_for(job),store.put)
        elif task == 'study_final':
            from .final_verification import verify
            engine.clear()
            results=verify(project, DATA/key, progress_for(job))
            project['studyFinalVerification']=results
        elif task == 'study':
            from .study import run
            engine.clear()
            results = run(project, DATA/key, job['options'].get('phase','casting'), progress_for(job), store.put)
        elif task == 'speed':
            from .speed_benchmark import compare
            engine.clear()
            results = compare(project, DATA/key, progress_for(job))
        elif task == 'fasth3':
            from .fasth3 import compare,animate_references
            engine.clear()
            scene=next((s for s in project['scenes'] if s['id']==job['target']),None)
            if not scene or not scene.get('image'):raise ValueError('FastH3와 비교할 장면 이미지를 선택해 주세요.')
            if project.get('visualStyle')=='animation3d':animate_references(project,scene,DATA/key,engine,progress_for(job),store.put)
            results=compare(project,scene,DATA/key,checker,progress_for(job),store.put,repeats=max(1,min(2,int(job['options'].get('repeats',2)))))
        else: raise ValueError('지원하지 않는 비교 작업입니다.')
        project.setdefault('benchmarks', {})[task] = results; store.put(project)
        from .evaluation import write_evaluation
        _, manifest = write_evaluation(project, DATA/key)
        backup(project, [f['name'] for f in manifest['files']] + ['evaluation-manifest.json'])
    elif kind == 'voice_candidate':
        from .voice_candidates import generate_voice_candidate
        actor=next(a for a in project['actors']if a['id']==job['target'])
        name=generate_voice_candidate(project,actor,job['options']['description'],DATA/key,progress_for(job),store.put)
        backup(project,[name])
    elif kind == 'voices':
        from .audio_pipeline import design_voices
        engine.clear()
        design_voices(project, DATA / key, progress_for(job), lambda p: store.put(p))
        backup(project, [a['voiceReference'] for a in project['actors'] if a.get('voiceReference')])
    elif kind == 'dub':
        from .audio_pipeline import design_voices, clone_dialogue, measure_recordings, dialogue_text
        from .lipsync import dub_video, check_dub, check_lipsync_target
        engine.clear()
        design_voices(project, DATA / key, progress_for(job, 0, 0.1), lambda p: store.put(p))
        scenes = [s for s in project['scenes'] if s['id'] == job['target']] if job['target'] else [s for s in project['scenes'] if not s.get('dubbedVideo')]
        for i, scene in enumerate(scenes):
            if not scene.get('video'): raise ValueError('장면 영상을 먼저 생성해 주세요.')
            samples = scene.get('videoCheck', {}).get('samples', [])
            visible=[a for a in project['actors']if a['id']in scene['actorIds']]
            mixed=any(not is_human(a)for a in visible)
            if any(s.get('detectedFaces', 1) != 1 for s in samples) and not (mixed and len([a for a in visible if is_human(a)])==1 and job['options'].get('acceptReview')): raise ValueError('입 모양을 맞출 사람 화자 한 명을 확인해 주세요. 비인간 캐릭터가 함께 있으면 장면을 직접 검토한 후 생성해 주세요.')
            progress = progress_for(job, 0.1 + i * 0.9/max(1,len(scenes)), 0.9/max(1,len(scenes)))
            progress(0.05, scene['title'] + ' · 배우 목소리로 대사를 생성합니다.')
            audio, meta = clone_dialogue(project, scene, DATA / key, progress, job['options'].get('voiceModel', 'voice_clone'))
            store.put(project)
            progress(0.35, scene['title'] + ' · 음성과 입 모양을 맞춥니다.')
            name, dub_meta = dub_video(scene, DATA / key, progress)
            actors, refs = actor_refs(project, scene)
            refs={a['id']:refs[a['id']]for a in actors if is_human(a)}
            target_check,target_files=check_lipsync_target(name,refs,checker,DATA/key)
            dub_meta['targetCheck']=target_check
            if mixed and target_check['status']!='matched':raise ValueError('입 모양 모델이 사람 배우를 선택했는지 확인하지 못했습니다. 대상 얼굴을 검토해 주세요.')
            progress(0.85, scene['title'] + ' · 합성 영상 전체 프레임의 배우 얼굴을 확인합니다.')
            check = with_character_review(check_dub(DATA / key / name, refs, checker, DATA / key),actors)
            progress(.94,'최종 영상의 실제 음성을 다시 인식하고 배우 목소리와 비교합니다.')
            extracted=name.replace('.mp4','-speech.wav')
            subprocess.run(['ffmpeg','-v','error','-y','-i',str(DATA/key/name),'-vn','-ar','16000','-ac','1',str(DATA/key/extracted)],check=True,capture_output=True,timeout=60)
            measured=measure_recordings(project,DATA/key,[{'actorId':scene['voiceMeta']['actorId'],'audio':extracted,'text':dialogue_text(scene),'speakerDuration':scene['voiceMeta']['speakerWindowSeconds']}],name.removesuffix('.mp4')+'-speech')['cases'][0]
            from .voice_quality import voice_quality_check
            voice_check=voice_quality_check(measured)
            voice_check['note']='최종 MP4의 AAC 음성을 추출해 측정했습니다. '+voice_check['note']
            scene.update(dubbedVideo=name, dubMeta=dub_meta, dubCheck=check,dubVoiceAudio=extracted,dubVoiceCheck=voice_check, status='dubbed')
            project.pop('export', None); store.put(project)
            backup(project, [audio, name, extracted,check['contactSheet'],*target_files])
    else: raise ValueError('알 수 없는 생성 작업입니다.')
    completed = {'image_candidates':'이미지 후보 생성 완료 · 비교하고 선택하세요', 'animation':'애니메이션 캐릭터·장면 이미지 준비됨 · 영상 생성 전', 'plan': '시나리오 구성 완료 · 이미지 생성 전', 'direction': '연출 제안 준비됨 · 확인 후 적용하세요', 'character': '새 캐릭터 후보 생성 완료 · 원하는 후보를 선택하세요', 'cast': '캐릭터 기준 이미지 준비됨 · 확인 후 장면 생성', 'storyboard': '장면 이미지 생성 완료 · 영상 생성 전', 'image': '장면 이미지 생성 완료', 'video': '장면 영상 생성 완료', 'voices': '배우 기준 목소리 생성 완료', 'dub': '대사·입 모양 생성 완료', 'export': '최종 영상 연결 완료', 'upscale': '선택 장면 업스케일 완료', 'benchmark': '모델 비교 완료'}
    completed.update(image_repair='현재 이미지 수정 후보 준비됨 · 비교 후 선택하세요',continuity_check='시각 연속성 검사 완료 · 검토 결과를 확인하세요',produce='초안 영상 준비 완료 · 영상과 음성을 검토해 주세요.',voice_candidate='배우 목소리 후보 생성 완료',quality_case='모델 영상 품질 비교 완료',quality_image_case='모델 이미지 품질 비교 완료',quality_voice_case='모델 음성 품질 비교 완료',quality_verify_dialogue='전체 대화 음성 검사 완료')
    completed['world_proposal']='세계관 변경안 준비됨 · 확인 후 저장하세요.'
    if job.get('nested'):return
    store.job_update(job['id'], 'done', progress=1, message=completed[kind], seconds=round(time.time() - started, 2))

def worker(cloud=False):
    while not stop.wait(0.5):
        job = store.next(cloud_only=cloud)
        if not job: continue
        runtime['cloudWorking'if cloud else'working'] = {'project': job['project'], 'kind': job['kind']}
        try: run_job(job)
        except Exception as e:
            log.exception('Generation failed: %s', job['kind'])
            error = str(e)[:600]
            runtime['lastError'] = error
            store.job_update(job['id'], 'failed', error=error, message=error)
            def failed(p):
                if job['kind']=='world_proposal':return
                p['status'] = 'error'
                for s in p['scenes']:
                    if s.get('status') in ['imaging', 'animating']: s['status'] = 'error'
            store.update(job['project'], failed)
            if not cloud:engine.clear()
        finally: runtime['cloudWorking'if cloud else'working'] = None

@asynccontextmanager
async def lifespan(app):
    store.recover()
    for cloud in (False,True):threading.Thread(target=worker,args=(cloud,),daemon=True).start()
    yield
    stop.set()

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

@app.middleware('http')
async def boundary(request, call_next):
    if SECRET and not secrets.compare_digest(request.headers.get('x-scene-origin-key', ''), SECRET): return JSONResponse({'detail': 'Origin access denied'}, status_code=403)
    if request.method not in ['GET', 'HEAD', 'OPTIONS']:
        origin = request.headers.get('origin')
        if origin and origin not in [ORIGIN, str(request.base_url).rstrip('/')]: return JSONResponse({'detail': 'Origin mismatch'}, status_code=403)
    try:
        if int(request.headers.get('content-length', 0)) > 6 * 1024 * 1024: return JSONResponse({'detail': '사진은 6MB 이하로 올려 주세요.'}, status_code=413)
    except ValueError: return JSONResponse({'detail': 'Invalid content length'}, status_code=400)
    if ACCESS_MODE == 'account':
        identity=Accounts(store).identity(request.cookies.get(AUTH_COOKIE))
        request.state.identity=identity
        request.state.session='account:'+identity['id']if identity else None
        public=request.url.path in ('/login','/api/auth/login','/api/auth/me','/api/auth/logout','/api/health') or request.url.path.startswith('/assets/')
        if not public and not identity:
            response=JSONResponse({'detail':'로그인이 필요합니다.'},status_code=401)if request.url.path.startswith('/api/')else RedirectResponse('/login?next='+request.url.path+('?' + request.url.query if request.url.query else ''),status_code=303)
            response.headers['Cache-Control']='no-store'
            return response
        # Former public report routes must enforce the same project ownership.
        if identity:
            for prefix,pointer in [('/api/showcase','showcase.json'),('/api/evaluation','evaluation-project.json'),('/api/study','study-published.json')]:
                if request.url.path==prefix or request.url.path.startswith(prefix+'/'):
                    marker=DATA/pointer
                    if marker.exists():
                        try:
                            target=store.get(json.loads(marker.read_text())['project'],request.state.session)
                            if not ProjectLocks(store).allowed(target,request.cookies.get(AUTH_COOKIE,'')):raise KeyError(target['id'])
                        except KeyError:return JSONResponse({'detail':'프로젝트를 찾을 수 없습니다.'},status_code=404,headers={'Cache-Control':'no-store'})
    elif ACCESS_MODE == 'shared':
        request.state.session = 'scene-shared-demo'
    else:
        token = request.cookies.get(COOKIE)
        if not token or len(token) != 64: token = secrets.token_hex(32); request.state.new_session = token
        request.state.session = token
    response = await call_next(request)
    if getattr(request.state, 'new_session', None): response.set_cookie(COOKIE, token, httponly=True, secure=bool(ORIGIN), samesite='lax', max_age=30*86400)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    stable_report=pathlib.Path(request.url.path).name.startswith('evaluation-')
    response.headers['Cache-Control'] = 'no-store' if ACCESS_MODE=='account' else ('private, max-age=3600, immutable' if '/media/' in request.url.path and not stable_report else 'no-store')
    response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
    return response

class LoginRequest(BaseModel):
    username: str = Field(min_length=1,max_length=100)
    password: str = Field(min_length=1,max_length=1024)

@app.get('/login')
def login_page():return FileResponse(PUBLIC/'login.html')

@app.get('/api/auth/me')
def account_me(request:Request):
    identity=getattr(request.state,'identity',None)
    return {'enabled':ACCESS_MODE=='account','user':{'username':identity['username']}if identity else None}

@app.post('/api/auth/login')
def account_login(req:LoginRequest,request:Request):
    if ACCESS_MODE!='account':raise HTTPException(404)
    try:token=Accounts(store).login(req.username,req.password)
    except RuntimeError as e:raise HTTPException(429,str(e))
    if not token:raise HTTPException(401,'아이디 또는 비밀번호를 확인해 주세요.')
    Accounts(store).logout(request.cookies.get(AUTH_COOKIE))
    response=JSONResponse({'ok':True,'username':req.username})
    response.set_cookie(AUTH_COOKIE,token,httponly=True,secure=bool(ORIGIN),samesite='lax',max_age=SESSION_SECONDS)
    return response

@app.post('/api/auth/logout')
def account_logout(request:Request):
    Accounts(store).logout(request.cookies.get(AUTH_COOKIE))
    response=JSONResponse({'ok':True});response.delete_cookie(AUTH_COOKIE,secure=bool(ORIGIN),httponly=True,samesite='lax')
    return response

def owned(key, request):
    try:
        project=store.get(key, None if ACCESS_MODE == 'shared' else request.state.session)
        if not ProjectLocks(store).allowed(project,request.cookies.get(AUTH_COOKIE,'')):raise HTTPException(423,'잠긴 프로젝트입니다. 보관함에서 잠금을 해제해 주세요.')
        return project
    except KeyError: raise HTTPException(404, '프로젝트를 찾을 수 없습니다.')

def idle(project):
    if store.busy(project['id']): raise HTTPException(409, '진행 중인 작업이 끝난 뒤 수정할 수 있습니다.')

def queue(key, kind, target='', options=None):
    try: return {'jobId': store.enqueue(key, kind, target, options)}
    except ValueError as e: raise HTTPException(409, str(e))
    except KeyError: raise HTTPException(404,'프로젝트가 삭제 중이거나 없습니다.')

def present(project):
    root=project.get('seriesId',project['id'])
    siblings=[p for p in store.list() if p.get('seriesId',p['id'])==root]
    project={**project,'protected':ProjectLocks(store).hidden(project),'episodes':[{'id':p['id'],'title':p['title'],'number':p.get('episodeNumber',1),'season':p.get('seasonNumber',1),'status':p['status']}for p in sorted(siblings,key=lambda p:(p.get('seasonNumber',1),p.get('episodeNumber',1)))]}
    from .series_bible import view as bible_view
    if not project.get('readOnly'):project['seriesBibleView']=bible_view(store,project)
    if project.get('qualityStudy'):
        from .quality_benchmark import download_states,EVAL
        project={**project,'qualityStudy':{**project['qualityStudy'],'modelDownloads':{repo:row['status']for repo,row in download_states().items()}}}
        access=EVAL/'access-status.json'
        if access.is_file():project['qualityStudy']['modelAccess']=json.loads(access.read_text())
    return {**project, 'actors': [{**a, 'candidates': candidate_records(a)} for a in project['actors']], 'jobs': store.jobs(project['id']), 'scenes': [{**s, **({'imageCandidates':[{**c,'selectable':c.get('basedOn')==direction_fingerprint(project,s)}for c in s['imageCandidates']]} if s.get('imageCandidates') else {}), **({'continuityStale': stale_continuity(project,s)} if s.get('continuity') else {})} for s in project['scenes']]}

class NewProject(BaseModel):
    storyMode:Literal['expand','faithful']='expand'
    scenario: str = Field(min_length=10)
    genre: Literal['로맨스 미스터리', '스릴러', '휴먼 드라마', '코미디'] = '로맨스 미스터리'
    targetDuration: int = Field(default=20,ge=5)
    aspectRatio: Literal['16:9','9:16'] = '16:9'
    professionalCoverage: bool = False

class ProjectEdit(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default='', max_length=500)

class Generate(BaseModel):
    kind: Literal['produce','plan', 'cast', 'storyboard', 'image', 'image_candidates', 'video', 'export', 'benchmark', 'voices', 'dub', 'upscale']
    sceneId: str = ''
    candidateCount: Literal[2,4,6] = 4
    mode: Literal['quality', 'preview'] = 'quality'
    acceptReview: bool = False
    plannerModel: Literal['planner','planner38','bedrock_gpt_astra','bedrock_gpt_sol','bedrock_kimi_k3','bedrock_opus46','bedrock_opus48','bedrock_opus5'] | None = None
    imageModel: Literal['image', 'image21'] | None = None
    videoModel: Literal['auto', 'video', 'kandinsky6', 'minimax_h3', 'fasth3', 'singularity_v2'] | None = None
    task: Literal['image', 'video', 'voice', 'planner', 'omni', 'anyid', 'lipsync', 'fallback', 'fasth3'] = 'image'
    voiceModel: Literal['voice_clone', 'moss_voice', 'fish_s2', 'fish_drama3'] | None = None
    dialogueAudioMode: Literal['native','locked_clone'] = 'native'
    voiceConditioning: Literal['dialogue','actor','none'] = 'dialogue'
    silent: bool = False
    upscaleScale: Literal[2, 2.25, 4] = 2

class SceneAdd(BaseModel):
    afterSceneId: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=5)
    dialogue: str = ''
    continuePrevious: bool = False

class LinePerformance(BaseModel):
    actorId:str
    text:str
    emotion:Literal['neutral','urgent','anxious','angry','whisper','shocked','sad','firm']='neutral'
    direction:str=''

class SceneEdit(BaseModel):
    imageContinuity: str | None = None
    motionContinuity: str | None = None
    noDialogueSoundProfile: Literal['silence','rain','rain_train'] | None = None
    dialogueDirections:list[LinePerformance]|None=None
    soundDesign: str | None = None
    soundGainDb: float | None = Field(default=None,ge=-60,le=6)
    soundStart: float | None = Field(default=None,ge=0,lt=120)
    generationDuration: float | None = Field(default=None,ge=4,le=15)
    editDuration: float | None = Field(default=None,gt=0,le=15)
    voiceover: bool | None = None
    description: str | None = None
    actorIds: list[str] | None = None
    promptMode: Literal['direct','assisted'] | None = None
    framingMode: Literal['prompt','controls'] | None = None
    negativePrompt: str | None = None
    clearFramingOverrides: bool = False
    visualPrompt: str | None = Field(default=None, min_length=1)
    motionPrompt: str | None = Field(default=None, min_length=1)
    dialogue: str | None = None
    camera: Literal['locked', 'push', 'pull', 'pan', 'tilt', 'track', 'orbit'] | None = None
    shotSize: Literal['wide','medium','close','detail','two_shot','over_shoulder'] | None = None
    angle: Literal['three_quarter','side','low','high','front'] | None = None
    favorite: bool | None = None

class ActorRoleEdit(BaseModel):
    role: Literal['lead','supporting']

class ImageCandidateSelection(BaseModel):
    candidateId: str = Field(min_length=1,max_length=64)

class CharacterCandidate(BaseModel):
    visualPrompt: str = Field(min_length=1)
    description: str = Field(min_length=1)

class CharacterSelection(BaseModel):
    portrait: str = Field(min_length=1, max_length=150)

class DirectionRequest(BaseModel):
    instruction: str = Field(min_length=1)

class DirectionAccept(BaseModel):
    proposalId: str = Field(min_length=1,max_length=64)

@app.get('/api/health')
def health(request:Request):
    if ACCESS_MODE=='account' and not getattr(request.state,'identity',None):return {'service':'SCENE','ready':True}
    from .cinematography import DIRECTOR_VERSION
    from .bedrock_planner import available
    return {'danceSwapSupport':False,'storyModesSupport':True,'bedrockPlanners':available(DATA),'performanceSupport':True,'soundtrackSupport':True,'noDialogueAudioSupport':True,'shotContinuitySupport':True,'actorCandidateQueue':True,'cinematographyVersion':DIRECTOR_VERSION,'service': 'SCENE', 'ready': (DATA / 'models.ready').exists(), 'working': bool(runtime['working']), 'models': ACTIVE_MODELS, 'selection':SELECTION, 'fastH3':fast_h3_status(),'singularityV2':singularity_status(), 'identity': {'method': 'FaceNet/VGGFace2 cosine', 'threshold': 0.62, 'sampledFrames': 'all', 'displayedFrames': 3, 'guarantee': False}}

def fast_h3_status():
    tested=DATA/'fasth3-tested.json'
    if not tested.exists():return {'ready':False}
    status=json.loads(tested.read_text())
    spec=json.loads(pathlib.Path(__file__).with_name('fasth3.json').read_text())
    return {**status,'ready':bool(status.get('ready') and status.get('revision')==spec['revision'])}

def singularity_status():
    folder=pathlib.Path('/opt/scene-singularity-v2');marker=folder/'tested.json'
    try:
        status=json.loads(marker.read_text());verified=json.loads((folder/'verified.json').read_text())
        return {**status,'ready':bool(status.get('ready')and status.get('revision')==verified.get('revision'))}
    except (OSError,ValueError):return {'ready':False}

@app.get('/api/projects')
def list_projects(request: Request):
    locks=ProjectLocks(store);items=[p for p in store.list(None if ACCESS_MODE=='shared'else request.state.session)if not p.get('type','').startswith('shopping_')and p.get('type')not in ('dance_swap','dance_study')];summaries=[]
    with store.lock:deleting={row[0]for row in store.db.execute('SELECT project FROM project_deletions')}
    for p in items:
        if not locks.allowed(p,request.cookies.get(AUTH_COOKIE,''))or p.get('previousEpisodeId'):continue
        root=p.get('seriesId',p['id'])
        summaries.append({**{k:p.get(k)for k in ['id','title','description','scenario','synopsis','createdAt','updatedAt','status']},
          'actors':[{'portrait':a.get('portrait')}for a in p.get('actors',[])],
          'scenes':[{k:s.get(k)for k in ['image','video']}for s in p.get('scenes',[])],
          'export':({'isDraft':p['export'].get('isDraft',False)}if p.get('export')else None),'protected':locks.hidden(p),'deleting':p['id']in deleting,'episodeCount':sum(x.get('seriesId',x['id'])==root for x in items)})
    protected=[p for p in items if not p.get('previousEpisodeId')and locks.hidden(p)]
    return {'projects':summaries,'models':ACTIVE_MODELS,'accessMode':ACCESS_MODE,'lockedCount':len(protected),'hiddenCount':sum(not locks.allowed(p,request.cookies.get(AUTH_COOKIE,''))for p in protected)}


class ActorCreate(BaseModel):
    name: str = Field(min_length=1,max_length=100)
    description: str = Field(min_length=5)
    visualPrompt: str = Field(min_length=5)
    role: Literal['lead','supporting'] = 'supporting'
@app.post('/api/projects/{key}/actors',status_code=201)
def add_actor(key:str,req:ActorCreate,request:Request):
    p=owned(key,request);idle(p)
    if any(a['name']==req.name.strip()for a in p['actors']):raise HTTPException(422,'배우 이름을 구분할 수 있게 입력해 주세요.')
    p['actors'].append({'id':'actor_'+uuid.uuid4().hex[:10],'name':req.name.strip(),'description':req.description,'visualPrompt':req.visualPrompt,'role':req.role,'kind':'human','seed':secrets.randbelow(2**31)})
    store.put(p);backup(p,[]);return present(p)

class VoiceCandidateRequest(BaseModel):
    description: str = Field(min_length=5)
class VoiceCandidateChoice(BaseModel):
    reference: str = Field(min_length=1,max_length=150)
@app.post('/api/projects/{key}/actors/{actor_id}/voice-candidates',status_code=202)
def voice_candidate(key:str,actor_id:str,req:VoiceCandidateRequest,request:Request):
    p=owned(key,request)
    actor=next((a for a in p['actors']if a['id']==actor_id),None)
    if not actor or not can_speak(actor):raise HTTPException(422,'목소리를 만들 캐릭터를 선택해 주세요.')
    return queue(key,'voice_candidate',actor_id,{'description':req.description})
@app.post('/api/projects/{key}/actors/{actor_id}/voice-select')
def voice_select(key:str,actor_id:str,req:VoiceCandidateChoice,request:Request):
    from .voice_candidates import select_voice
    p=owned(key,request);idle(p)
    actor=next((a for a in p['actors']if a['id']==actor_id),None)
    if not actor:raise HTTPException(404,'배우를 찾을 수 없습니다.')
    try:select_voice(p,actor,req.reference)
    except ValueError as e:raise HTTPException(422,str(e))
    store.put(p);backup(p,[]);return present(p)

class LockRequest(BaseModel):
    password: str = Field(min_length=1,max_length=1024)
    accountPassword: str = Field(default='',max_length=1024)
    action: Literal['hide','unlock','lock','unhide'] = 'unlock'

def owner_for_lock(key,request):
    if ACCESS_MODE!='account':raise HTTPException(409,'계정 로그인에서 사용할 수 있습니다.')
    try:return store.get(key,request.state.session)
    except KeyError:raise HTTPException(404,'프로젝트를 찾을 수 없습니다.')

@app.get('/api/vault')
def list_vault(request:Request):
    if ACCESS_MODE!='account':raise HTTPException(404)
    locks=ProjectLocks(store);rows=[]
    for p in store.list(request.state.session):
        if p.get('previousEpisodeId')or not locks.hidden(p):continue
        row=locks.row(p);rows.append({'id':p['id'],'passwordSet':bool(row[0]),'unlocked':locks.allowed(p,request.cookies.get(AUTH_COOKIE,''))})
    return {'projects':rows}

class VaultVisibilityRequest(BaseModel):
    action: Literal['show','hide']
    accountPassword: str = Field(default='',max_length=1024)

@app.post('/api/vault/visibility')
def vault_visibility(req:VaultVisibilityRequest,request:Request):
    if ACCESS_MODE!='account':raise HTTPException(404)
    locks=ProjectLocks(store);session=request.cookies.get(AUTH_COOKIE,'')
    if req.action=='hide':locks.hide_all(session)
    else:
        try:ok=locks.show_all(store.list(request.state.session),request.state.identity['id'],req.accountPassword,session)
        except RuntimeError as e:raise HTTPException(429,str(e))
        if not ok:raise HTTPException(403,'현재 계정 비밀번호를 확인해 주세요.')
    return list_projects(request)

@app.post('/api/projects/{key}/lock')
def project_lock(key:str,req:LockRequest,request:Request):
    p=owner_for_lock(key,request);locks=ProjectLocks(store);session=request.cookies.get(AUTH_COOKIE,'')
    if req.action=='hide':
        if locks.hidden(p):
            row=locks.row(p)
            if row[0]and not locks.allowed(p,session):raise HTTPException(423,'먼저 기존 비밀번호로 잠금을 해제해 주세요.')
        # Re-authentication is required when setting a password, including pending migrations.
        identity=request.state.identity
        try:verified=locks.authorize_setup(p,identity['id'],req.accountPassword,session)
        except RuntimeError as e:raise HTTPException(429,str(e))
        if not verified:raise HTTPException(403,'현재 계정 비밀번호를 확인해 주세요.')
        try:locks.configure(p,req.password)
        except ValueError as e:raise HTTPException(422,str(e))
        locks.hide_all(session)
        return {'ok':True,'hidden':True}
    if req.action=='unlock':
        try:ok=locks.unlock(p,req.password,session)
        except RuntimeError as e:raise HTTPException(429,str(e))
        if not ok:raise HTTPException(403,'프로젝트 비밀번호를 확인해 주세요.')
        return present(p)
    if req.action=='unhide':
        try:ok=locks.unlock(p,req.password,session)
        except RuntimeError as e:raise HTTPException(429,str(e))
        if not ok:raise HTTPException(403,'프로젝트 비밀번호를 확인해 주세요.')
        locks.unhide(p);return {'ok':True,'hidden':False}
    locks.hide_all(session);return {'ok':True}

@app.get('/api/quality-study')
def quality_study(request:Request):
    marker=DATA/'quality-study-project.json'
    if not marker.exists():raise HTTPException(404,'비교 자료를 준비하고 있습니다.')
    return present(owned(json.loads(marker.read_text())['project'],request))

@app.post('/api/projects', status_code=201)
def create(req: NewProject, request: Request):
    projects = store.list(None if ACCESS_MODE == 'shared' else request.state.session)
    if sum(p['createdAt'] > time.time() - 3600 for p in projects) >= 5: raise HTTPException(429, '시간당 최대 5개 프로젝트를 만들 수 있습니다.')
    p=store.create(request.state.session, req.scenario.strip(), req.genre);p.update(targetDuration=req.targetDuration,aspectRatio=req.aspectRatio,storyMode=req.storyMode);store.put(p);return present(p)

@app.get('/api/projects/{key}')
def get_project(key: str, request: Request): return present(owned(key, request))

def deletion_targets(key,request):
    token=None if ACCESS_MODE=='shared'else request.state.session
    try:source=store.get(key,token,include_deleting=True)
    except KeyError:raise HTTPException(404,'프로젝트를 찾을 수 없습니다.')
    if not ProjectLocks(store).allowed(source,request.cookies.get(AUTH_COOKIE,'')):raise HTTPException(423,'잠긴 항목을 먼저 표시해 주세요.')
    root=source.get('seriesId')or source['id']
    return source,[p for p in store.list(token)if (p.get('seriesId')or p['id'])==root]

@app.get('/api/projects/{key}/deletion')
def preview_deletion(key:str,request:Request):
    source,targets=deletion_targets(key,request)
    files=[file for p in targets for file in (store.root/p['id']).rglob('*')if file.is_file()]
    return {'title':source['title'],'projects':[{'id':p['id'],'title':p['title']}for p in targets],'fileCount':len(files),'bytes':sum(file.stat().st_size for file in files),'cloud':bool(os.environ.get('SCENE_BUCKET')),'busy':any(store.busy(p['id'])for p in targets)}

class DeleteProjectRequest(BaseModel):
    confirmTitle: str = Field(min_length=1,max_length=150)
    projectIds: list[str] = Field(min_length=1)

@app.delete('/api/projects/{key}')
def delete_project(key:str,req:DeleteProjectRequest,request:Request):
    from .deletion import delete_resources
    source,targets=deletion_targets(key,request)
    if req.confirmTitle!=source['title']:raise HTTPException(422,'삭제할 프로젝트 제목을 정확히 입력해 주세요.')
    if sorted(req.projectIds)!=sorted(p['id']for p in targets):raise HTTPException(409,'회차 구성이 바뀌었습니다. 삭제 범위를 다시 확인해 주세요.')
    try:return delete_resources(store,targets,os.environ.get('SCENE_BUCKET',''))
    except ValueError as e:raise HTTPException(409,str(e))
    except Exception:
        log.exception('Project resource cleanup incomplete')
        raise HTTPException(502,'리소스 정리가 완료되지 않았습니다. 삭제를 다시 시도하면 남은 리소스를 정리합니다.')

class BibleEdit(BaseModel):
    revision: int = Field(ge=0)
    title: str = Field(max_length=200)
    premise: str = Field(default='',max_length=30000)
    worldRules: str = Field(default='',max_length=30000)
    characters: str = Field(default='',max_length=30000)
    locations: str = Field(default='',max_length=30000)
    seasonArc: str = Field(default='',max_length=30000)
    openQuestions: str = Field(default='',max_length=30000)

class WorldConversation(BaseModel):
    text: str = Field(min_length=10,max_length=80000)

@app.put('/api/projects/{key}/series-bible')
def save_series_bible(key:str,req:BibleEdit,request:Request):
    from .series_bible import root_project,save
    source=owned(key,request);root=root_project(store,source);owned(root['id'],request)
    with store.resource_lock(root['id']),store.lock:
        idle(root)
        try:root=save(store,source,req.model_dump(),req.revision)
        except ValueError as e:raise HTTPException(409,str(e))
    backup(root,[]);return present(store.get(key))

@app.post('/api/projects/{key}/world-conversations',status_code=202)
def world_conversation(key:str,req:WorldConversation,request:Request):
    from .series_bible import root_project,add_conversation
    source=owned(key,request);root=root_project(store,source);owned(root['id'],request)
    with store.resource_lock(root['id']),store.lock:
        idle(root);root,record=add_conversation(store,source,req.text)
        job=store.enqueue(root['id'],'world_proposal','',{'conversationId':record['id'],'episodeProjectId':key})
    backup(root,[]);return {'jobId':job,'conversationId':record['id'],'project':present(store.get(key))}

@app.post('/api/projects/{key}/shared-cast')
def publish_series_cast(key:str,request:Request):
    import copy
    from .series_bible import root_project
    source=owned(key,request);root=root_project(store,source);owned(root['id'],request)
    with store.resource_lock(root['id']),store.lock:
        idle(root);idle(source)
        root=root_project(store,source)
        root.setdefault('sharedCastHistory',[]).append({'actors':root.get('sharedCast',[]),'source':root.get('sharedCastSourceId'),'createdAt':time.time()})
        root.update(sharedCast=copy.deepcopy(source['actors']),sharedCastSourceId=key);store.put(root)
    backup(root,[]);return present(store.get(key))

@app.post('/api/projects/{key}/shared-cast/import')
def import_series_cast(key:str,request:Request):
    import copy
    from .series_bible import root_project
    from .episodes import copy_cast_files,episode_context
    source=owned(key,request);root=root_project(store,source);owned(root['id'],request)
    with store.resource_lock(key),store.lock:
        idle(source);idle(root)
        if source.get('scenes'):raise HTTPException(409,'촬영 기획이나 결과가 있는 회차는 유지합니다. 시나리오 수정본에서 공통 캐릭터를 불러와 주세요.')
        root=root_project(store,source)
        if not root.get('sharedCast'):raise HTTPException(409,'먼저 공통 캐릭터를 등록해 주세요.')
        catalog=owned(root['sharedCastSourceId'],request)
        source.setdefault('castImportHistory',[]).append({'createdAt':time.time(),'actors':copy.deepcopy(source['actors'])})
        extras=copy.deepcopy(source['actors']);files=copy_cast_files(store,{**catalog,'actors':root['sharedCast']},source)
        names={a['name']for a in source['actors']};ids={a['id']for a in source['actors']}
        for actor in extras:
            if actor['name']in names:continue
            while actor['id']in ids:actor['id']='new_'+actor['id']
            ids.add(actor['id']);source['actors'].append(actor)
        source['castLocked']=bool(source['actors']and all(a.get('portrait')for a in source['actors']))
        if source.get('previousEpisodeId'):
            previous=owned(source['previousEpisodeId'],request);notes=source.get('episodeContext',{}).get('continuityNotes','')
            source['episodeContext']=episode_context(previous)
            if notes:source['episodeContext']['continuityNotes']=notes
        source['castVersion']=source.get('castVersion',1)+1;store.put(source)
    backup(source,files);return present(source)

class EpisodeRequest(BaseModel):
    seasonNumber: int | None = Field(default=None,ge=1,le=100)
    scenario: str = Field(min_length=10)
    continuityNotes: str = ''

@app.post('/api/projects/{key}/episodes',status_code=201)
def next_episode(key:str,req:EpisodeRequest,request:Request):
    with store.resource_lock(key):return _next_episode(key,req,request)

def _next_episode(key,req,request):
    source=owned(key,request)
    if req.continuityNotes:source={**source,'continuityNotes':req.continuityNotes}
    with store.lock:p,files=create_episode(store,source,request.state.session,req.scenario,req.seasonNumber)
    backup(p,files);return present(p)

@app.post('/api/projects/{key}/revisions',status_code=201)
def revise_story(key:str,req:NewProject,request:Request):
    with store.resource_lock(key):return _revise_story(key,req,request)

def _revise_story(key,req,request):
    source=owned(key,request)
    scenario=req.scenario.strip()
    if len(scenario)<10:raise HTTPException(422,'시나리오를 10자 이상 입력해 주세요.')
    revised=store.create(request.state.session,scenario,req.genre)
    revised.update(title=source['title'][:90]+' · 수정본',parentProjectId=key,targetDuration=req.targetDuration,aspectRatio=req.aspectRatio,storyMode=req.storyMode)

    files=[]
    if source.get('episodeContext')or source.get('seriesBible')or source.get('seriesId')or req.professionalCoverage:
        from .episodes import copy_cast_files
        files=copy_cast_files(store,source,revised)
        revised.update(productionVoiceModel=source.get('productionVoiceModel','fish_s2'))
        if source.get('episodeContext'):revised['episodeContext']=source['episodeContext']
        elif source.get('seriesBible')or source.get('seriesId'):
            from .episodes import episode_context
            revised['episodeContext']=episode_context(source)
        if req.professionalCoverage:
            revised.update(shootingContext=story_context(source),castLocked=False,title=source['title'][:80]+' · 촬영 수정본',fictionNotice=source.get('fictionNotice',''),endingCard=source.get('endingCard',''))
    if source.get('seriesBible')or source.get('seriesId')or ProjectLocks(store).hidden(source):
        revised.update(seriesId=source.get('seriesId',key),seasonNumber=source.get('seasonNumber',1),episodeNumber=source.get('episodeNumber',1))
    store.put(revised);backup(revised,files)
    return present(revised)

@app.patch('/api/projects/{key}/scenario')
def edit_draft_story(key:str,req:NewProject,request:Request):
    project=owned(key,request);idle(project)
    if project.get('scenes') or (project.get('actors')and not(project.get('episodeContext')or project.get('shootingContext')or project.get('seriesBible'))):raise HTTPException(409,'기존 결과는 보존됩니다. 시나리오 수정본을 만들어 다시 확장해 주세요.')
    if len(req.scenario.strip())<10:raise HTTPException(422,'시나리오를 10자 이상 입력해 주세요.')
    project.update(scenario=req.scenario.strip(),genre=req.genre,targetDuration=req.targetDuration,aspectRatio=req.aspectRatio,storyMode=req.storyMode);store.put(project)
    return present(project)

@app.patch('/api/projects/{key}')
def edit_project(key: str, req: ProjectEdit, request: Request):
    owned(key, request)
    title = req.title.strip()
    if not title: raise HTTPException(422, '프로젝트 제목을 입력해 주세요.')
    return present(store.edit_metadata(key, {'title': title, 'description': req.description.strip()}))

@app.post('/api/projects/{key}/generate', status_code=202)
def generate(key: str, req: Generate, request: Request):
    project = owned(key, request)
    if req.kind=='plan'and req.plannerModel and req.plannerModel.startswith('bedrock_'):
        from .bedrock_planner import available
        if req.plannerModel not in available(DATA):raise HTTPException(503,'이 Bedrock 모델은 서버 호출 검증을 진행 중입니다.')
    elif not (DATA / 'models.ready').exists(): raise HTTPException(503, '모델을 설치하고 있습니다. 준비가 끝난 후 생성할 수 있습니다.')
    if req.kind == 'plan' and project.get('castLocked') and not((project.get('episodeContext')or project.get('seriesBible'))and not project.get('scenes')): raise HTTPException(409, '배우가 확정된 프로젝트입니다. 새 이야기로 시작해 주세요.')
    if req.kind in ('video','dub','export') and any(stale_continuity(project,s) for s in project['scenes'] if not req.sceneId or s['id']==req.sceneId): raise HTTPException(409, '이전 영상이 바뀌었습니다. 해당 장면에서 이전 장면 이어받기를 다시 적용해 주세요.')
    if req.kind != 'plan' and not project['scenes']: raise HTTPException(400, '시나리오를 먼저 확장해 주세요.')
    if req.sceneId and req.sceneId not in [s['id'] for s in project['scenes']]: raise HTTPException(404, '장면을 찾을 수 없습니다.')
    if req.kind in ('image','image_candidates') and not req.sceneId: raise HTTPException(400, '다시 생성할 장면을 선택해 주세요.')
    if req.kind == 'image_candidates' and (not project.get('castLocked') or any(not a.get('portrait') for a in project['actors'])): raise HTTPException(409, '배우 기준을 먼저 확정해 주세요.')
    if req.kind == 'storyboard' and any(not a.get('portrait') for a in project['actors']): raise HTTPException(409, '캐릭터 기준 이미지를 먼저 만들고 확인해 주세요.')
    if req.kind in ['video', 'export'] and not project.get('castLocked'): raise HTTPException(409, '배우와 장면 이미지를 먼저 확정해 주세요.')
    if req.kind in ('video','produce')and req.videoModel=='singularity_v2'and not singularity_status()['ready']:raise HTTPException(503,'Singularity v2 준비·실측 중입니다.')
    if req.kind == 'video':
        from .conversation import resolve_video_route, dialogue_turns
        if (req.videoModel or SELECTION['video'])=='fasth3' and not fast_h3_status()['ready']:raise HTTPException(503,'FastH3 실제 생성·검토를 진행 중입니다. 실측을 마친 후 선택할 수 있습니다.')
        scenes = [s for s in project['scenes'] if s['id'] == req.sceneId] if req.sceneId else [s for s in project['scenes'] if not s.get('video')]
        if not scenes: raise HTTPException(400, '생성할 장면을 선택해 주세요.')
        if (req.videoModel or SELECTION['video'])in ('video','kandinsky6')and any(s.get('generationDuration',s.get('editDuration',5))>5.2 for s in scenes):raise HTTPException(422,'5초를 넘는 장면은 H3 또는 FastH3를 선택해 주세요.')
        try:
            scene_routes={s['id']:resolve_video_route(project,s,req.videoModel or SELECTION['video'],fast_h3_status()['ready'])for s in scenes}
            for s in scenes:
                if scene_routes[s['id']]=='fasth3'and str(s.get('dialogue','')).strip():dialogue_turns(project,s)
        except ValueError as e:raise HTTPException(409,str(e))
        if any(not s.get('image') or s.get('castVersion') != project['castVersion'] for s in scenes): raise HTTPException(409, '현재 배우를 참조한 이미지를 먼저 만들어 주세요.')
        if not req.acceptReview and any(s.get('imageCheck', {}).get('status') != 'matched' for s in scenes): raise HTTPException(409, '배우 얼굴을 직접 확인한 뒤 생성해 주세요.')
    if req.kind=='upscale':
        targets=[s for s in project['scenes'] if s['id']==req.sceneId] if req.sceneId else [s for s in project['scenes'] if s.get('favorite')]
        if not targets or any(not s.get('video') for s in targets):raise HTTPException(409,'영상을 만든 뒤 마음에 드는 장면을 선택해 주세요.')
    video_model=req.videoModel or SELECTION['video']
    voice_model=SELECTION.get('nativeVoice','voice_clone')if req.kind=='video'and video_model=='minimax_h3'else req.voiceModel or SELECTION['voice']
    return queue(key, req.kind, req.sceneId, {'candidateCount':req.candidateCount,'mode': req.mode, 'acceptReview': req.acceptReview, 'plannerModel':req.plannerModel or SELECTION['planner'], 'imageModel': req.imageModel or SELECTION['image'], 'videoModel':video_model, 'sceneRoutes':scene_routes if req.kind=='video'else{},'task': req.task, 'voiceModel':voice_model, 'silent': req.silent, 'dialogueAudioMode':req.dialogueAudioMode,'voiceConditioning':req.voiceConditioning, 'upscaleScale':req.upscaleScale})

@app.post('/api/projects/{key}/scenes/{scene_id}/image-candidates/select')
def select_image_candidate(key: str, scene_id: str, req: ImageCandidateSelection, request: Request):
    owned(key,request)
    with store.lock:
        project=owned(key,request); idle(project)
        scene=next((s for s in project['scenes'] if s['id']==scene_id),None)
        if not scene: raise HTTPException(404)
        candidate=next((c for c in scene.get('imageCandidates',[]) if c['id']==req.candidateId),None)
        if not candidate: raise HTTPException(404,'이미지 후보를 찾을 수 없습니다.')
        if candidate['basedOn']!=direction_fingerprint(project,scene): raise HTTPException(409,'배우 또는 장면 설정이 바뀐 후보입니다. 새 후보를 생성해 주세요.')
        if scene.get('image')==candidate['image']: return present(project)
        if candidate.get('baseImage')and candidate['baseImage']!=scene.get('image'):raise HTTPException(409,'수정 기준 이미지가 바뀌었습니다. 현재 이미지에서 다시 수정해 주세요.')
        from .shot_repair import snapshot_take
        snapshot_take(scene,'select_image_candidate')
        invalidate_scene(scene)
        scene.update(candidate.get('sceneChanges',{}))
        scene.update(image=candidate['image'],imageMeta=candidate['imageMeta'],imageCheck=candidate['imageCheck'],
            seed=candidate['seed'],castVersion=project['castVersion'],status='image_ready')
        candidate['basedOn']=direction_fingerprint(project,scene)
        project.pop('export',None); store.put(project)
    backup(project,[])
    return present(project)

class SceneOrder(BaseModel):
    sceneIds: list[str]
@app.post('/api/projects/{key}/scene-order')
def reorder_scenes(key:str,req:SceneOrder,request:Request):
    p=owned(key,request);idle(p);existing={s['id']:s for s in p['scenes']}
    if len(req.sceneIds)!=len(existing)or set(req.sceneIds)!=set(existing):raise HTTPException(422,'모든 장면을 한 번씩 지정해 주세요.')
    p['scenes']=[existing[i]for i in req.sceneIds];p.pop('export',None);store.put(p);return present(p)

@app.put('/api/projects/{key}/scenes/{scene_id}/start-image')
async def upload_start_image(key:str,scene_id:str,request:Request):
    p=owned(key,request);idle(p);scene=next((s for s in p['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404,'장면을 찾을 수 없습니다.')
    payload=bytearray()
    async for chunk in request.stream():
        payload.extend(chunk)
        if len(payload)>6*1024*1024:raise HTTPException(413,'사진은 6MB 이하로 올려 주세요.')
    try:
        image=Image.open(io.BytesIO(payload));image.load();image=ImageOps.exif_transpose(image).convert('RGB')
        if min(image.size)<160 or image.width*image.height>20_000_000:raise ValueError('size')
        image.thumbnail((2048,2048))
    except Exception:raise HTTPException(422,'160px 이상, 2천만 화소 이하의 이미지를 올려 주세요.')
    history={k:v for k,v in scene.items()if k in ['image','imageMeta','video','videoMeta','dubbedVideo','dubMeta','continuity']}
    if history:scene.setdefault('takeHistory',[]).append(history)
    name='start-upload-'+uuid.uuid4().hex[:10]+'.png';image.save(DATA/key/name)
    invalidate_scene(scene);scene.pop('continuity',None);scene.update(image=name,status='image_ready',castVersion=p['castVersion'],imageMeta={'source':'user_upload'},imageCheck={'status':'review','note':'사용자가 올린 시작 이미지입니다. 배우와 구도를 확인해 주세요.'})
    p.pop('export',None);store.put(p);backup(p,[name]);return present(p)

@app.post('/api/projects/{key}/scenes', status_code=201)
def add_scene(key: str, req: SceneAdd, request: Request):
    owned(key, request)
    with store.lock:
        project = owned(key, request); idle(project)
        source = next((s for s in project['scenes'] if s['id'] == req.afterSceneId), None)
        if not source: raise HTTPException(404, '기준 장면을 찾을 수 없습니다.')
        title, description = req.title.strip(), req.description.strip()
        if not title or len(description) < 5: raise HTTPException(422, '제목과 5자 이상의 장면 설명을 입력해 주세요.')
        number = max([int(s['id'][1:]) for s in project['scenes'] if re.fullmatch(r's[0-9]+',s['id'])] or [0]) + 1
        scene = {'id': 's'+str(number), 'title':title, 'description':description, 'dialogue':req.dialogue.strip(),
            'actorIds':list(source['actorIds']), 'duration':5.0, 'seed':secrets.randbelow(2**31),
            'visualPrompt':description,
            'motionPrompt':description, 'promptMode':'direct','framingMode':'prompt','camera':'push', 'shotSize':source.get('shotSize','medium'),
            'angle':source.get('angle','three_quarter'), 'status':'draft','aspectRatio':project.get('aspectRatio','16:9')}
        style = source.get('visualStyle') or project.get('visualStyle')
        if style: scene['visualStyle'] = style
        files = []
        if req.continuePrevious:
            try: files.append(apply_last_frame(project, scene, source, DATA/key))
            except ValueError as e: raise HTTPException(409, str(e))
        project['scenes'].insert(project['scenes'].index(source)+1, scene)
        project.pop('export',None); project['status']='storyboard'; store.put(project)
    backup(project,files)
    return {**present(project), 'addedSceneId':scene['id']}

@app.post('/api/projects/{key}/scenes/{scene_id}/continue')
def continue_scene(key: str, scene_id: str, request: Request):
    owned(key, request)
    with store.lock:
        project = owned(key, request); idle(project)
        index = next((i for i,s in enumerate(project['scenes']) if s['id']==scene_id), None)
        if index is None: raise HTTPException(404)
        if index == 0: raise HTTPException(409, '첫 장면은 이전 장면에서 이어갈 수 없습니다.')
        try: image = apply_last_frame(project, project['scenes'][index], project['scenes'][index-1], DATA/key)
        except ValueError as e: raise HTTPException(409, str(e))
        store.put(project)
    backup(project,[image])
    return present(project)

@app.get('/api/projects/{key}/scenes/{scene_id}/image-prompt')
def inspect_image_prompt(key: str,scene_id: str,request: Request):
    project=owned(key,request)
    scene=next((s for s in project['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    actors=[a for a in project['actors']if a['id']in scene['actorIds']]
    return image_prompt(scene,actors)

@app.get('/api/projects/{key}/scenes/{scene_id}/video-prompt')
def inspect_video_prompt(key: str,scene_id: str,request: Request,route: str='kandinsky6',voiceConditioning:Literal['dialogue','actor','none']='dialogue'):
    requested_route=route
    project=owned(key,request)
    scene=next((s for s in project['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    from .conversation import resolve_video_route, dialogue_turns, reference_actors
    try:route=resolve_video_route(project,scene,route,fast_h3_status()['ready'])
    except ValueError as e:raise HTTPException(409,str(e))
    if requested_route=='singularity_v2'and scene.get('dialogue'):
        from .fasth3 import singularity_prompt
        turns=dialogue_turns(project,scene);refs=reference_actors(project,scene,turns);speaker=next(a for a in refs if a['id']==turns[0]['actorId'])
        if len(turns)==1:return {'route':'singularity_v2','prompt':singularity_prompt(scene,refs,speaker,voiceConditioning!='none',voiceConditioning),'negativePrompt':'','timingNote':'음성 참조 방식과 원문 대사를 반영했습니다. 실제 생성 파일·모델 버전은 생성 기록에 저장합니다.'}
    if route in ('fasth3','minimax_h3','singularity_v2')and not str(scene.get('dialogue','')).strip():
        from .fasth3 import ambience_payload
        payload=ambience_payload(project,scene,DATA/key,'singularity_v2'if requested_route=='singularity_v2'else'fasth3')
        return {'route':route,'prompt':payload['prompt'],'negativePrompt':'','dialogueDirections':[],'sourceImagePrompt':scene.get('visualPrompt',''),'sourceMotionPrompt':scene.get('motionPrompt',''),'framingMode':scene.get('framingMode','controls'),'timingNote':'대사 없는 컷입니다. 음성 합성 없이 환경음을 함께 생성합니다.'}
    if route in ('fasth3','minimax_h3'):
        try:
            turns=dialogue_turns(project,scene);refs=reference_actors(project,scene,turns)
            speaker=next(a for a in refs if a['id']==turns[0]['actorId'])
            cached=scene.get('voiceMeta',{});timed=cached.get('turns',[])
            timing_known=cached.get('text')==scene.get('dialogue')and[(t['actorId'],t['text'])for t in timed]==[(t['actorId'],t['text'])for t in turns]
            result=video_prompt(scene,'fasth3',refs,speaker,'\n'.join(t['text']for t in turns),turns=timed if timing_known else turns)
            result['route']=route
            result['timingNote']='저장된 대사 음성의 발화 시간까지 반영했습니다.'if timing_known else'대사 음성을 생성한 뒤 발화 시간과 침묵 구간을 추가합니다. 생성 기록에는 확정 프롬프트를 보관합니다.'
            return result
        except ValueError as e:raise HTTPException(409,str(e))
    visible=[a for a in project['actors']if a['id']in scene['actorIds']]
    humans=[a for a in visible if is_human(a)]or[a for a in project['actors']if is_human(a)]
    speaker=humans[0]if len(humans)==1 else None
    if route in ('minimax_h3','fasth3') and speaker is None:raise HTTPException(409,'이 동시 음성 경로는 화자 한 명을 선택할 수 있는 장면이 필요합니다. 이미지→영상 경로에서는 여러 인물을 사용할 수 있습니다.')
    refs=list(visible)
    if speaker and speaker not in refs:refs.append(speaker)
    from .audio_pipeline import dialogue_text
    try:return video_prompt(scene,route,refs,speaker,dialogue_text(scene) if route in ('minimax_h3','fasth3') else scene.get('dialogue',''))
    except ValueError as e:raise HTTPException(422,str(e))

@app.patch('/api/projects/{key}/actors/{actor_id}/role')
def edit_actor_role(key: str,actor_id: str,req: ActorRoleEdit,request: Request):
    project=owned(key,request);idle(project)
    actor=next((a for a in project['actors']if a['id']==actor_id),None)
    if not actor:raise HTTPException(404)
    actor['role']=req.role;store.put(project);return present(project)

@app.patch('/api/projects/{key}/scenes/{scene_id}')
def edit_scene(key: str, scene_id: str, req: SceneEdit, request: Request):
    project = owned(key, request); idle(project)
    scene = next((s for s in project['scenes'] if s['id'] == scene_id), None)
    if not scene: raise HTTPException(404)
    changes = req.model_dump(exclude_none=True,exclude={'clearFramingOverrides'})
    if 'actorIds' in changes and any(a not in [actor['id']for actor in project['actors']]for a in changes['actorIds']):raise HTTPException(422,'등록되지 않은 등장인물입니다.')
    changed = {k: v for k, v in changes.items() if (bool(scene.get(k))if k=='voiceover'else scene.get(k)) != v}
    if 'generationDuration'in changed and float(changed.get('editDuration',scene.get('editDuration',scene.get('duration',5))))>changed['generationDuration']+.01:raise HTTPException(422,'생성 길이는 편집 길이 이상이어야 합니다. 편집 길이도 함께 줄여 주세요.')
    if 'editDuration'in changed:
        if changed['editDuration']>float(changed.get('generationDuration',scene.get('generationDuration',scene.get('duration',5.04))))+.01:raise HTTPException(422,'편집 길이 이상으로 생성 길이를 먼저 지정해 주세요 (최대 15초).')
        meta=scene.get('voiceMeta',{});end=max([t['start']+t['duration']for t in meta.get('turns',[])]+[meta.get('duration',0)/max(1,meta.get('tempoRatio',1))])
        if 'dialogue'not in changed and end>changed['editDuration']+.05:raise HTTPException(422,'현재 대사가 잘리는 편집 길이입니다. 대사를 수정하거나 길이를 늘려 주세요.')
    if changed.get('soundStart',scene.get('soundStart',0))>=changed.get('editDuration',scene.get('editDuration',scene.get('duration',5))):raise HTTPException(422,'효과음 시작은 이 컷의 편집 길이보다 짧아야 합니다.')
    if 'dialogueDirections'in changed:
        from .conversation import dialogue_turns
        proposed={**scene,**changed}
        try:valid={(t['actorId'],t['text'])for t in dialogue_turns(project,proposed)}if proposed.get('dialogue')else set()
        except ValueError as e:raise HTTPException(422,str(e))
        if any((t['actorId'],t['text'])not in valid for t in changed['dialogueDirections']):raise HTTPException(422,'연기 지시의 배우와 대사가 현재 장면과 일치하지 않습니다. 대사를 확인해 주세요.')
    if req.clearFramingOverrides:scene.pop('framingOverrides',None)
    elif any(k in changed for k in ['camera','shotSize','angle']):
        scene['framingOverrides']={**scene.get('framingOverrides',{}),**{k:changed[k]for k in ['camera','shotSize','angle']if k in changed}}
    if not changed:
        if req.clearFramingOverrides:store.put(project)
        return present(project)
    from .shot_repair import snapshot_take
    snapshot_take(scene,'scene_edit')
    if any(k in changed for k in ['visualPrompt','shotSize','angle','actorIds','promptMode','framingMode','negativePrompt','imageContinuity']): invalidate_scene(scene)
    elif any(k in changed for k in ['camera', 'motionPrompt','voiceover','dialogueDirections','motionContinuity','generationDuration']):
        for field in ['video', 'videoMeta', 'videoCheck']: scene.pop(field, None)
        scene['status'] = 'image_ready' if scene.get('image') else 'draft'
        invalidate_dub(scene)
    if 'dialogue' in changed or 'dialogueDirections'in changed: invalidate_dub(scene)
    scene.update(changed)
    if 'generationDuration'in changed:scene['duration']=changed['generationDuration']
    safety_files=[]
    if 'noDialogueSoundProfile' in changed and scene.get('video'):
        from .non_dialogue import ensure_speech_free
        safety_files=ensure_speech_free(scene,DATA/key)
    if any(k not in ('favorite','soundDesign')for k in changed):
        if project.get('export'):project.setdefault('exportHistory',[]).append(project.pop('export'))
    store.put(project)
    if safety_files:backup(project,safety_files)
    return present(project)

class TakeRestoreRequest(BaseModel):
    takeId: str
@app.post('/api/projects/{key}/scenes/{scene_id}/takes/restore')
def restore_take(key:str,scene_id:str,req:TakeRestoreRequest,request:Request):
    import copy
    p=owned(key,request);idle(p);scene=next((s for s in p['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    take=next((t for t in scene.get('takeHistory',[])if t.get('id')==req.takeId and t.get('before')),None)
    if not take:raise HTTPException(404,'저장된 컷 버전을 찾을 수 없습니다.')
    from .shot_repair import snapshot_take
    snapshot_take(scene,'before_restore');history=scene['takeHistory'];candidates=scene.get('imageCandidates',[]);restored=copy.deepcopy(take['before']);scene.clear();scene.update(restored,takeHistory=history,imageCandidates=candidates)
    if p.get('export'):p.setdefault('exportHistory',[]).append(p.pop('export'))
    store.put(p);backup(p,[]);return present(p)

class ShotRepairRequest(BaseModel):
    instruction: str = Field(min_length=3)
    resultingVisualPrompt: str | None = Field(default=None,min_length=1)
    motionPrompt: str | None = None
class ContinuityReviewRequest(BaseModel):
    notes: str = ''
@app.post('/api/projects/{key}/scenes/{scene_id}/repair',status_code=202)
def repair_shot(key:str,scene_id:str,req:ShotRepairRequest,request:Request):
    p=owned(key,request);scene=next((s for s in p['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    if not scene.get('image'):raise HTTPException(409,'수정할 현재 이미지가 없습니다.')
    if not p.get('castLocked'):raise HTTPException(409,'배우를 먼저 확정해 주세요.')
    return queue(key,'image_repair',scene_id,req.model_dump(exclude_none=True))
@app.post('/api/projects/{key}/scenes/{scene_id}/continuity-review',status_code=202)
def review_shot(key:str,scene_id:str,req:ContinuityReviewRequest,request:Request):
    p=owned(key,request);idle(p);scene=next((s for s in p['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    if not scene.get('image'):raise HTTPException(409,'검사할 현재 이미지가 없습니다.')
    scene['continuityNotes']=req.notes;store.put(p)
    return queue(key,'continuity_check',scene_id,{})

@app.post('/api/projects/{key}/scenes/{scene_id}/direction',status_code=202)
def suggest_direction(key: str,scene_id: str,req: DirectionRequest,request: Request):
    project=owned(key,request)
    if not(DATA/'models.ready').exists():raise HTTPException(503,'연출 모델을 준비하고 있습니다.')
    if not any(s['id']==scene_id for s in project['scenes']):raise HTTPException(404)
    return queue(key,'direction',scene_id,{'instruction':req.instruction.strip()})

@app.post('/api/projects/{key}/scenes/{scene_id}/direction/apply')
def apply_direction(key: str,scene_id: str,req: DirectionAccept,request: Request):
    project=owned(key,request);idle(project)
    scene=next((s for s in project['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    proposal=scene.get('directionProposal')
    if not proposal or proposal['id']!=req.proposalId:raise HTTPException(404,'연출 제안을 찾을 수 없습니다.')
    if proposal['basedOn']!=direction_fingerprint(project,scene):raise HTTPException(409,'장면 또는 캐릭터가 변경되었습니다. 현재 설정으로 연출을 다시 제안해 주세요.')
    scene.setdefault('directionHistory',[]).append({'proposal':proposal,'before':{k:scene.get(k)for k in (*DIRECTION_FIELDS,'image','video','dubbedVideo')},'appliedAt':time.time()})
    invalidate_scene(scene)
    scene.update({k:proposal[k]for k in DIRECTION_FIELDS})
    scene['promptMode']='assisted';scene['interpretationWarnings']=proposal.get('warnings',[])
    scene.pop('directionProposal',None);project.pop('export',None)
    store.put(project);backup(project,[])
    return present(project)

@app.post('/api/projects/{key}/actors/{actor_id}/candidates', status_code=202)
def generate_character(key: str, actor_id: str, req: CharacterCandidate, request: Request):
    project = owned(key, request)
    if not (DATA/'models.ready').exists(): raise HTTPException(503, '생성 모델을 준비하고 있습니다.')
    if not any(a['id']==actor_id for a in project['actors']): raise HTTPException(404, '캐릭터를 찾을 수 없습니다.')
    return queue(key, 'character', actor_id, {'visualPrompt':req.visualPrompt.strip(), 'description':req.description.strip(), 'seed':secrets.randbelow(2**31)})

@app.post('/api/projects/{key}/actors/{actor_id}/select')
def select_character(key: str, actor_id: str, req: CharacterSelection, request: Request):
    project = owned(key, request); idle(project)
    actor = next((a for a in project['actors'] if a['id']==actor_id), None)
    if not actor: raise HTTPException(404)
    candidate = next((c for c in candidate_records(actor) if c['portrait']==req.portrait), None)
    if not candidate: raise HTTPException(404, '이 캐릭터의 후보를 찾을 수 없습니다.')
    if candidate.get('selectable') is False: raise HTTPException(409, '사람 얼굴 하나를 확인하지 못한 후보입니다. 다시 생성해 주세요.')
    if actor.get('portrait')==candidate['portrait']: return present(project)
    had_portrait=bool(actor.get('portrait'))
    actor['candidates'] = candidate_records(actor)
    for field in ('portrait','portraitModel','referenceHash','visualPrompt','description','seed'):
        if candidate.get(field) is not None: actor[field] = candidate[field]
    if had_portrait:invalidate_cast(project)
    project['status']='cast_ready'
    store.put(project); backup(project, [])
    return present(project)

@app.put('/api/projects/{key}/actors/{actor_id}/portrait')
async def upload_portrait(key: str, actor_id: str, request: Request):
    project = owned(key, request); idle(project)
    actor = next((a for a in project['actors'] if a['id'] == actor_id), None)
    if not actor: raise HTTPException(404)
    chunks = []; size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 6 * 1024 * 1024: raise HTTPException(413, '사진은 6MB 이하로 올려 주세요.')
        chunks.append(chunk)
    try:
        Image.MAX_IMAGE_PIXELS = 20_000_000
        image = Image.open(io.BytesIO(b''.join(chunks))); image.load(); image = ImageOps.exif_transpose(image).convert('RGB')
        if min(image.size) < 160: raise ValueError('작은 이미지')
        image.thumbnail((1536, 1536))
    except Exception: raise HTTPException(400, '가로·세로 160px 이상의 JPG 또는 PNG 사진을 올려 주세요.')
    # GPU-independent face validation runs outside the async event loop.
    # Worker already serializes all normal embedding checks; uploads are idle.
    try: faces = await asyncio.to_thread(checker.embeddings, image) if is_human(actor) else [None]
    except Exception: raise HTTPException(503, '얼굴 검사기를 준비하고 있습니다. 잠시 후 다시 시도해 주세요.')
    if len(faces) != 1: raise HTTPException(400, '얼굴이 하나만 뚜렷하게 보이는 정면 사진을 사용해 주세요.')
    name = f'{actor_id}-upload-{uuid.uuid4().hex[:8]}.png'; image.save(media(key, name))
    had_portrait=bool(actor.get('portrait'))
    actor['candidates'] = candidate_records(actor)
    actor.update(portrait=name, portraitModel={'repo': '사용자 기준 사진'}, referenceHash=hashlib.sha256(media(key, name).read_bytes()).hexdigest())
    if had_portrait:invalidate_cast(project)
    store.put(project); backup(project, [name])
    return present(project)

@app.get('/api/projects/{key}/media/{name}')
def project_media(key: str, name: str, request: Request):
    project=owned(key, request)
    if getattr(request.state,'shared_dance',False):
        results=[project['dance'].get('result',{}),*project['dance'].get('history',[])]
        allowed={a.get('portrait')for a in project['actors']}|{r.get(k)for r in results for k in ['video','clean','poster','report','native']}|{photo['portrait']for photo in project['dance'].get('photos',[])}
        if name not in allowed:raise HTTPException(404)
    if pathlib.Path(name).name != name or name.startswith('.'): raise HTTPException(404)
    file = media(key, name)
    if not file.is_file() or file.suffix not in ['.png', '.jpg', '.mp4', '.srt', '.json', '.wav']: raise HTTPException(404)
    return FileResponse(file)

@app.put('/api/projects/{key}/actors/{actor_id}/voice')
async def upload_voice(key: str, actor_id: str, request: Request):
    project = owned(key, request); idle(project)
    actor = next((a for a in project['actors'] if a['id'] == actor_id), None)
    if not actor: raise HTTPException(404)
    text = unquote(request.headers.get('x-reference-text', '')).strip()
    if not 3 <= len(text) <= 500: raise HTTPException(400, '기준 녹음에서 읽은 대사를 함께 입력해 주세요.')
    chunks = []; size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 6*1024*1024: raise HTTPException(413, '기준 음성은 6MB 이하로 올려 주세요.')
        chunks.append(chunk)
    stamp = uuid.uuid4().hex[:8]; source = media(key, f'voice-upload-{stamp}.bin'); source.write_bytes(b''.join(chunks))
    name = f'{actor_id}-voice-reference-{stamp}.wav'
    def convert():
        info = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_format', '-of', 'json', str(source)], timeout=20))
        duration = float(info['format']['duration'])
        if not 3 <= duration <= 20: raise ValueError('기준 음성은 3~20초 길이로 올려 주세요.')
        subprocess.run(['ffmpeg','-y','-i',str(source),'-vn','-ar','24000','-ac','1','-c:a','pcm_s16le',str(media(key,name))], check=True, capture_output=True, timeout=30)
        return duration
    try: duration = await asyncio.to_thread(convert)
    except ValueError as e: raise HTTPException(400, str(e))
    except Exception: raise HTTPException(400, '재생할 수 있는 WAV·MP3·M4A 음성을 올려 주세요.')
    finally: source.unlink(missing_ok=True)
    actor.update(voiceReference=name, voiceReferenceText=text, voiceReferenceHash=hashlib.sha256(media(key,name).read_bytes()).hexdigest(), voiceVersion=actor.get('voiceVersion',0)+1, voiceModel={'repo':'사용자 기준 음성'}, voiceMeta={'duration':duration,'sampleRate':24000})
    invalidate_voice(project, actor_id); store.put(project); backup(project,[name])
    return present(project)

@app.get('/api/showcase')
def showcase():
    pointer = DATA / 'showcase.json'
    if not pointer.exists(): return {'project': None}
    project = store.get(json.loads(pointer.read_text())['project'])
    return {'project': {**project, 'readOnly': True}}

@app.get('/api/showcase/media/{name}')
def showcase_media(name: str):
    pointer = DATA / 'showcase.json'
    if not pointer.exists(): raise HTTPException(404)
    project = store.get(json.loads(pointer.read_text())['project'])
    allowed = {a.get('portrait') for a in project['actors']}
    allowed.update(a.get('voiceReference') for a in project['actors'])
    for s in project['scenes']:
        allowed.update([s.get('image'), s.get('video'), s.get('videoCheck', {}).get('contactSheet')])
        allowed.update([s.get('voiceAudio'),s.get('dubVoiceAudio'), s.get('dubbedVideo'), s.get('dubCheck', {}).get('contactSheet')])
        allowed.update([s.get('upscaledVideo'),s.get('upscaleCheck',{}).get('contactSheet')])
        allowed.update(f.get('image') for f in s.get('videoCheck', {}).get('samples', []))
    allowed.update(project.get('export', {}).get(k) for k in ['video', 'subtitles', 'report'])
    if name not in allowed: raise HTTPException(404)
    return FileResponse(media(project['id'], name))

@app.get('/')
def index(): return FileResponse(PUBLIC / 'index.html')

def evaluation_project():
    pointer = DATA / 'evaluation-project.json'
    if not pointer.exists(): raise HTTPException(404, '평가 결과를 준비하고 있습니다.')
    return store.get(json.loads(pointer.read_text())['project'])

@app.get('/evaluation')
def evaluation_page(): return FileResponse(PUBLIC / 'evaluation.html')

@app.get('/api/evaluation')
def evaluation_report():
    from .evaluation import build_evaluation
    project = evaluation_project()
    return build_evaluation({**project,'jobs':store.jobs(project['id'])}, DATA/project['id'])

@app.get('/api/evaluation/media/{name}')
def evaluation_media(name: str):
    from .evaluation import evidence_names
    project = evaluation_project(); folder = DATA/project['id']
    allowed=set(evidence_names(project,folder))
    # A manifest cannot hash itself, but is an explicitly public evidence output.
    if (folder/'evaluation-manifest.json').is_file():allowed.add('evaluation-manifest.json')
    if name not in allowed: raise HTTPException(404)
    return FileResponse(folder/name)

def published_study():
    pointer=DATA/'study-published.json'
    if not pointer.is_file():raise HTTPException(404,'검증한 드라마 결과를 준비하고 있습니다.')
    marker=json.loads(pointer.read_text())
    if not marker.get('ready') or not re.fullmatch('[a-f0-9]{32}',marker.get('project','')):raise HTTPException(404)
    folder=DATA/marker['project'];snapshot=folder/'study-public-snapshot.json'
    if not snapshot.is_file():raise HTTPException(404)
    body=snapshot.read_bytes()
    if hashlib.sha256(body).hexdigest()!=marker.get('snapshotSHA256'):raise HTTPException(404)
    return json.loads(body),folder

@app.get('/study')
def study_page():return FileResponse(PUBLIC/'study.html')

@app.get('/api/study')
def study_report():return published_study()[0]

@app.get('/api/study/media/{name}')
def study_media(name:str):
    snapshot,folder=published_study()
    allowed=set()
    media_keys={'portrait','voiceReference','image','video','audio','sourceAudio','voiceAudio','dubVoiceAudio','inputSpeech','dubbedVideo','contactSheet','subtitles','webSubtitles','report','upscaledVideo'}
    def walk(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key in media_keys and isinstance(item,str) and pathlib.Path(item).name==item and (folder/item).is_file():allowed.add(item)
                walk(item)
        elif isinstance(value,list):
            for item in value:walk(item)
    walk(snapshot)
    if name not in allowed:raise HTTPException(404)
    return FileResponse(folder/name)

app.mount('/assets', StaticFiles(directory=str(PUBLIC)), name='assets')


@app.put('/api/projects/{key}/scenes/{scene_id}/soundtrack')
async def upload_soundtrack(key:str,scene_id:str,request:Request):
    from .soundtrack import normalize_sound
    p=owned(key,request);idle(p)
    scene=next((s for s in p['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    chunks=[];size=0
    async for chunk in request.stream():
        size+=len(chunk)
        if size>20*1024*1024:raise HTTPException(413,'환경음·효과음은 20MB 이하로 올려 주세요.')
        chunks.append(chunk)
    name=f'{scene_id}-sound-{uuid.uuid4().hex[:8]}.wav';source=media(key,name+'.upload');source.parent.mkdir(parents=True,exist_ok=True)
    try:
        source.write_bytes(b''.join(chunks));await asyncio.to_thread(normalize_sound,source,media(key,name))
    except Exception:raise HTTPException(422,'재생 가능한 WAV·MP3·M4A 파일을 올려 주세요.')
    finally:source.unlink(missing_ok=True)
    # Re-read after decoding, and refuse a concurrent queued project mutation.
    p=owned(key,request);idle(p);scene=next(s for s in p['scenes']if s['id']==scene_id)
    scene['soundTrack']=name;scene.setdefault('soundGainDb',-18);scene.setdefault('soundStart',0)
    if p.get('export'):p.setdefault('exportHistory',[]).append(p.pop('export'))
    store.put(p);backup(p,[name]);return present(p)

@app.delete('/api/projects/{key}/scenes/{scene_id}/soundtrack')
def detach_soundtrack(key:str,scene_id:str,request:Request):
    p=owned(key,request);idle(p);scene=next((s for s in p['scenes']if s['id']==scene_id),None)
    if not scene:raise HTTPException(404)
    scene.pop('soundTrack',None)
    if p.get('export'):p.setdefault('exportHistory',[]).append(p.pop('export'))
    store.put(p);backup(p,[]);return present(p)
