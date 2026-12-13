"""Transparent task-specific measurements; no invented perceptual quality ratings."""
import hashlib
import json
import math
import pathlib
import statistics
import time
from .voice_quality import VOICE_CRITERIA,voice_quality_check

RUBRIC = {
    'version': 'scene-task-v1',
    'image': '배우 특징 60점(평균 cosine×60) + 인물 수 30점 + 파일 디코딩 10점',
    'video': '전체 프레임 배우 통과율 50점 + 평균 배우 cosine 20점 + 인물 수 일치율 15점 + 전체 디코딩 8점 + 목표 길이 7점',
    'voice': '기준 화자 cosine 45점 + 다른 배우 대비 차이 15점(min(차이/0.2,1)) + 한국어 정확도 30점(1−정규화 CER) + 장면 길이 적합 5점 + 신호 검사 5점',
    'scope': '동일 가상 배우 2명과 작은 한국어 드라마 과제의 자동 측정 점수. 파일 생성 성공률은 별도 표시. 보편적 모델 순위·동일성 확률·청취 MOS가 아닙니다.',
    'limitations': '이 가중치는 초기 결과를 관측한 뒤 정한 내부 기준입니다. 얼굴 검사는 표정·가림의 영향을 받으며, 자동 점수는 연출 준수·움직임 자연스러움·연기·음소 동기화를 평가하지 않습니다. 직접 검토 메모와 함께 판단하세요.',
    'faceThreshold': 0.62, 'targetSeconds': 121 / 24,
    'voiceReviewThresholds':VOICE_CRITERIA,
}

def bounded(value):
    value=float(value)
    if not math.isfinite(value):raise ValueError('Non-finite metric')
    return min(1.,max(0.,value))
def mean(values): return statistics.mean(values) if values else None

def group_result(task,model,rows,complete):
    measured=[row['measurement'] for row in rows if row.get('measurement')]
    return {'task':task,'modelKey':model,'model':rows[0].get('model'),'cases':len(rows),
            'generated':sum(row['status']=='generated'for row in rows),'measured':len(measured),
            'score':round(mean([m['score']for m in measured]),1)if len(measured)==len(rows)and complete else None,
            'complete':bool(complete),'reviewCases':sum(bool((row.get('measurement')or{}).get('reviewRequired')or row.get('manualReview',{}).get('status')=='review')for row in rows),
            'directReviewIssues':sum(row.get('manualReview',{}).get('status')=='review'for row in rows),'metrics':{key:round(mean([m[key]for m in measured if m.get(key)is not None]),4)
                for key in ['meanCosine','framePassRate','speakerCosine','speakerMargin','normalizedKoreanCER']if any(m.get(key)is not None for m in measured)}}

def image_measure(row, folder):
    from PIL import Image
    check = row.get('faceCheck', {})
    values = [a['cosine'] for a in check.get('actors', []) if a.get('cosine') is not None]
    expected = check.get('expectedFaces')
    if not values or expected is None: return None
    try:
        with Image.open(folder / row['image']) as image: image.verify()
        decoded = True
    except Exception: decoded = False
    count_ok = check.get('detectedFaces') == expected
    return {'score': round(60 * bounded(mean(values)) + 30 * count_ok + 10 * decoded, 1),
            'meanCosine': round(mean(values), 4), 'faceCountPassed': count_ok, 'decoded': decoded,
            'reviewRequired':check.get('status')!='matched' or not decoded}

def video_measure(row, folder):
    sequence = row.get('sequenceCheck') or row.get('faceCheck', {}).get('sequence', {})
    frames = sequence.get('frames', [])
    # Representative-frame results never masquerade as full-clip measurements.
    if not frames or len(frames) != sequence.get('scannedFrames'): return None
    values = [a['cosine'] for frame in frames for a in frame.get('actors', []) if a.get('cosine') is not None]
    if not values: return None
    passed = mean([frame.get('status') == 'matched' for frame in frames])
    counts = mean([frame.get('detectedFaces') == frame.get('expectedFaces') and frame.get('expectedFaces', 0) > 0 for frame in frames])
    meta = row.get('metadata', {})
    duration = row.get('faceCheck', {}).get('duration')
    if duration is None and meta.get('fps'): duration = meta.get('frames', 0) / meta['fps']
    if not duration: return None
    timing = abs(duration - RUBRIC['targetSeconds']) <= 0.16
    return {'score': round(50 * passed + 20 * bounded(mean(values)) + 15 * counts + 8 + 7 * timing, 1),
            'meanCosine': round(mean(values), 4), 'minimumCosine': sequence.get('minimumCosine'),
            'framePassRate': round(passed, 4), 'faceCountRate': round(counts, 4),
            'scannedFrames': len(frames), 'reviewFrames': sequence.get('reviewFrames', []),
            'duration': round(duration, 4), 'durationPassed': timing, 'reviewRequired':sequence.get('status')!='matched' or not timing}

def voice_measure(row, folder):
    from scipy.io import wavfile
    import numpy as np
    required = ['speakerCosine', 'speakerMargin', 'normalizedKoreanCER']
    if any(row.get(key) is None for key in required): return None
    try:
        rate, samples = wavfile.read(folder / row['audio'])
        if np.issubdtype(samples.dtype, np.integer): samples = samples.astype('float64') / np.iinfo(samples.dtype).max
        rms = float(np.sqrt(np.mean(np.square(samples.astype('float64')))))
        clipping = float(np.mean(np.abs(samples) >= .999))
        duration = len(samples) / rate
        valid = bool(np.isfinite(samples).all() and duration >= .3 and rms >= .0001 and clipping < .01)
    except Exception: return None
    duration_ok = duration <= RUBRIC['targetSeconds'] * 1.3
    return {'score': round(45 * bounded(row['speakerCosine']) + 15 * bounded(row['speakerMargin'] / .2)
                          + 30 * bounded(1-row['normalizedKoreanCER']) + 5 * duration_ok + 5 * valid, 1),
            **{key: row[key] for key in required}, 'duration': round(duration, 4), 'durationPassed': duration_ok,
            'signalPassed': valid, 'rms': round(rms, 5), 'clippedFraction': round(clipping, 5),
            'reviewRequired':voice_quality_check(row)['status']!='matched' or not valid or not duration_ok}

def build_evaluation(project, folder):
    folder = pathlib.Path(folder); groups = []; evidence = []
    methods = {'image': image_measure, 'video': video_measure, 'voice': voice_measure, 'anyid': video_measure, 'omni': video_measure, 'fasth3':video_measure}
    for task, measure in methods.items():
        benchmark = project.get('benchmarks', {}).get(task, {})
        by_model = {}
        for original in benchmark.get('cases', []):
            row = {key: original.get(key) for key in ['modelKey', 'sceneId', 'actorId', 'status', 'error', 'seconds', 'model', 'image', 'video', 'audio', 'contactSheet', 'text', 'transcript', 'seed', 'inputImage', 'inputImageHash', 'referenceHashes', 'references', 'castVersion', 'metadata', 'scenePrompt', 'actorPrompts'] if key in original}
            row.update(task=task, run=benchmark.get('run'))
            if original.get('manualReview'):row['manualReview']=original['manualReview']
            try: row['measurement'] = measure(original, folder) if row.get('status') == 'generated' else None
            except (KeyError, ValueError, TypeError): row['measurement'] = None
            evidence.append(row); by_model.setdefault(row['modelKey'], []).append(row)
        for model, rows in by_model.items():
            groups.append(group_result(task,model,rows,benchmark.get('complete')))
        if task=='omni' and benchmark.get('cases'):
            native=[]
            for original in benchmark['cases']:
                row={k:original.get(k)for k in ['modelKey','model','sceneId','actorId','status','error','seconds','audio','text','transcript']}
                try:measurement=voice_measure(original,folder)if original.get('status')=='generated'else None
                except (ValueError,TypeError,KeyError):measurement=None
                row.update(task='voice_native',run=benchmark.get('run'),measurement=measurement)
                native.append(row);evidence.append(row)
            groups.append(group_result('voice_native','minimax_h3',native,benchmark.get('complete')))
    # Edited demonstration shots are deliberately separate from the paired A/B.
    curated = []
    for scene in project.get('scenes', []):
        if scene.get('image'):
            row = {'image': scene['image'], 'faceCheck': scene.get('imageCheck', {}), 'sceneId': scene['id']}
            curated.append({'sceneId': scene['id'], 'image': scene['image'], 'measurement': image_measure(row, folder), 'model': scene.get('imageMeta', {}).get('model')})
    specs={}
    for name in ['models.json','candidates.json']: specs.update(json.loads(pathlib.Path(__file__).with_name(name).read_text()))
    running_task=next((job.get('options',{}).get('task') for job in project.get('jobs',[]) if job.get('state') in ['running','queued'] and job.get('kind')=='benchmark'),None)
    for task, model in [('video','kandinsky6'),('anyid','anyid'),('omni','minimax_h3')]:
        if not any(group['modelKey']==model for group in groups):
            groups.append({'task':task,'modelKey':model,'model':specs[model],'cases':0,'generated':0,'measured':0,
                           'score':None,'complete':False,'status':'running' if task==running_task else 'not_tested','metrics':{}})
    history = [{'task': entry['task'], 'run': entry['report'].get('run'),
                'cases': [{key: case.get(key) for key in ['modelKey','sceneId','actorId','status','error','video','audio','image','manualReview']} for case in entry['report'].get('cases', [])]}
               for entry in project.get('evaluationHistory', [])]
    for group in groups:
        group['historicalFailures']=sum(c.get('status')=='failed' and c.get('modelKey')==group['modelKey']
            for entry in history if entry['task']==('omni' if group['task']=='voice_native'else group['task']) for c in entry['cases'])
    return {'version': 1, 'createdAt': time.time(), 'project': project['id'], 'title': project['title'],
            'rubric': RUBRIC, 'groups': groups, 'cases': evidence, 'curatedImages': curated,'activeTest':running_task,
            'actors':[{k:actor.get(k)for k in ['id','name','portrait','referenceHash','voiceReference','voiceReferenceHash']}for actor in project.get('actors',[])],
            'history': history, 'review': project.get('evaluationReview', {}),
            'final': project.get('export'), 'archive': project.get('evaluationArchive'),'environment':project.get('evaluationEnvironment'),
            'alternatives':project.get('evaluationAlternatives',[]),
            'upscales':[{k:scene.get(k) for k in ['id','upscaledVideo','upscaleMeta','upscaleCheck','upscaleReview']} for scene in project.get('scenes',[]) if scene.get('upscaledVideo')],
            'finalScenes':[{k:scene.get(k) for k in ['id','image','imageMeta','imageCheck','video','videoMeta','videoCheck','voiceAudio','voiceMeta','voiceCheck','dubbedVideo','dubMeta','dubCheck','dubVoiceAudio','dubVoiceCheck']} for scene in project.get('scenes',[])],
            'lipsync':project.get('benchmarks',{}).get('lipsync'),
            'unavailable':json.loads(pathlib.Path(__file__).with_name('availability.json').read_text())}

def evidence_names(project, folder):
    """Only reviewed output categories, never task files, logs, cookies or model data."""
    folder = pathlib.Path(folder); names = set()
    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ['portrait','voiceReference','image','video','audio','sourceAudio','voiceAudio','dubVoiceAudio','inputSpeech','dubbedVideo','contactSheet','subtitles','report','upscaledVideo'] and isinstance(item,str):
                    if pathlib.Path(item).name == item and (folder/item).is_file(): names.add(item)
                walk(item)
        elif isinstance(value, list):
            for item in value: walk(item)
    walk(project)
    for pattern in ['compare-*-report.json','fasth3-*-report.json','voice-compare-*-report.json','*-metrics.json','evaluation-*.json','evaluation-summary.pdf','image-evaluation-original-project.json']:
        names.update(file.name for file in folder.glob(pattern) if file.is_file() and file.name != 'evaluation-manifest.json')
    # Per-output provenance contains the actual worker version and sampling settings.
    for name in list(names):
        if (folder/(name+'.json')).is_file(): names.add(name+'.json')
    return sorted(names)

def write_evaluation(project, folder):
    folder = pathlib.Path(folder)
    report = build_evaluation(project, folder)
    (folder/'evaluation-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    files = []
    for name in private_archive_names(project,folder):
        path = folder/name
        files.append({'name':name, 'bytes':path.stat().st_size, 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = {'version':1,'project':project['id'],'createdAt':time.time(),'files':files}
    (folder/'evaluation-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    return report, manifest

def private_archive_names(project,folder):
    folder=pathlib.Path(folder);names=set(evidence_names(project,folder))
    # Preserve earlier versions and partial outputs even if a later step failed.
    # This list is for PRIVATE storage; public media still uses evidence_names.
    for pattern in ['*.png','*.jpg','*.mp4','*.wav','*.srt','*.mp4.json','*.wav.json']:
        names.update(file.name for file in folder.glob(pattern) if file.is_file())
    return sorted(names)

def archive_evaluation(project, folder, bucket, save):
    """Private durable evidence, SHA-256 manifest, verified S3 object sizes/metadata."""
    import boto3
    folder=pathlib.Path(folder); client=boto3.client('s3')
    project['evaluationEnvironment']=collect_environment()
    prefix=f'artifacts/{project["id"]}/'
    def upload(name):
        path=folder/name; digest=hashlib.sha256(path.read_bytes()).hexdigest()
        client.upload_file(str(path),bucket,prefix+name,ExtraArgs={'Metadata':{'sha256':digest}})
        head=client.head_object(Bucket=bucket,Key=prefix+name)
        if head['ContentLength']!=path.stat().st_size or head.get('Metadata',{}).get('sha256')!=digest:
            raise ValueError('S3 evidence verification failed: '+name)
        downloaded=hashlib.sha256()
        with client.get_object(Bucket=bucket,Key=prefix+name)['Body']as body:
            for chunk in iter(lambda:body.read(1024*1024),b''):downloaded.update(chunk)
        if downloaded.hexdigest()!=digest:raise ValueError('S3 downloaded SHA-256 differs: '+name)
    project['evaluationArchive']={'state':'uploading','bucket':bucket,'prefix':prefix}
    save(project)
    def snapshot():
        (folder/'evaluation-project-snapshot.json').write_text(json.dumps(project,ensure_ascii=False,indent=2))
        return write_evaluation(project,folder)[1]
    manifest=snapshot()
    for file in manifest['files']: upload(file['name'])
    upload('evaluation-manifest.json')
    project['evaluationArchive'].update(state='verified',files=len(manifest['files'])+1,
        initialVerifiedBytes=sum(file['bytes'] for file in manifest['files']),verifiedAt=time.time(),
        verification='SHA-256 manifest; S3 HeadObject size/metadata and downloaded object SHA-256 verified')
    save(project); snapshot()
    for name in ['evaluation-report.json','evaluation-project-snapshot.json','evaluation-manifest.json']: upload(name)
    return project['evaluationArchive']

def collect_environment():
    import subprocess,sys
    root=pathlib.Path(__file__).resolve().parents[2]
    packages=['torch','torchaudio','transformers','diffusers','huggingface-hub','facenet-pytorch','torchao','peft','qwen-tts','fish-speech',
              'numpy','scipy','pillow','av','accelerate','bitsandbytes','librosa','soundfile','sentencepiece','xgrammar']
    code='import importlib.metadata as m,json,sys; result={"python":sys.version.split()[0]};\nfor name in '+repr(packages)+':\n try: result[name]=m.version(name)\n except m.PackageNotFoundError: pass\nprint(json.dumps(result))'
    result={'collectedAt':time.time(),'note':'최종 검증 시점의 설치 환경입니다. 실제 모델 리비전·정밀도는 사례별 기록을 확인하세요.','runtimes':{}}
    for name,executable in [('main',pathlib.Path(sys.executable)),('qwen_voice',root/'voice-env/bin/python'),('moss',root/'moss-env/bin/python'),('fish',pathlib.Path('/opt/dlami/nvme/scene-fish-env/bin/python')),('lipsync',root/'lipsync-env/bin/python'),('anyid',root/'anyid-env/bin/python')]:
        if executable.is_file():result['runtimes'][name]=json.loads(subprocess.check_output([str(executable),'-c',code],text=True,timeout=30))
    try:result['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,driver_version','--format=csv,noheader'],text=True,timeout=10).strip()
    except (FileNotFoundError,subprocess.SubprocessError):pass
    encoder=pathlib.Path.home()/'.cache/torch/checkpoints/20180402-114759-vggface2.pt'
    if encoder.is_file():result['faceEncoder']={'file':encoder.name,'sha256':hashlib.sha256(encoder.read_bytes()).hexdigest()}
    return result

if __name__ == '__main__':
    import argparse
    import os
    from .store import Store
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',required=True)
    parser.add_argument('--data',default=os.environ.get('SCENE_DATA','/opt/scene-studio/data'))
    parser.add_argument('--bucket')
    parser.add_argument('--publish',action='store_true')
    args=parser.parse_args(); database=Store(args.data); project=database.get(args.project)
    folder=pathlib.Path(args.data)/args.project
    if args.bucket:
        print(json.dumps(archive_evaluation(project,folder,args.bucket,database.put),ensure_ascii=False))
    else:
        report,manifest=write_evaluation(project,folder)
        print(json.dumps({'groups':report['groups'],'files':len(manifest['files'])},ensure_ascii=False))
    if args.publish:
        (pathlib.Path(args.data)/'evaluation-project.json').write_text(json.dumps({'project':project['id']}))
