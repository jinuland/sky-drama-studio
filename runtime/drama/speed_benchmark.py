"""Run the image/voice speed trial through the existing single-GPU queue."""
import json
import hashlib
import os
import pathlib
import subprocess
import time
from .inference import ALL_MODELS
from .audio_pipeline import measure_recordings

SMALL_VOICE = {'repo': 'Qwen/Qwen3-TTS-12Hz-0.6B-Base', 'revision': '5d83992436eae1d760afd27aff78a71d676296fc'}

def compare(project, folder, progress):
    root = pathlib.Path(__file__).resolve().parents[2]
    scene = project['scenes'][0]
    actors = [a for a in project['actors'] if a['id'] in scene['actorIds']]
    actor = next(a for a in actors if a.get('voiceReference'))
    cast = ' '.join('Image %d is the identity reference: %s.' % (i+1,a['visualPrompt']) for i,a in enumerate(actors))
    base = cast + ' Create ONE high-end stylized 3D animated feature film still. ' + scene['visualPrompt'] + ' Preserve exact age, hair, clothing, facial proportions of the scientist and exact blue color, transparent gelatinous material, round shape and sparkling eyes of the slime. Each character appears exactly once. No live-action skin, no text, no collage.'
    prompts = [base + ' Medium shot, three-quarter view, eye level. Scientist holds the slime tenderly in the laboratory.', base + ' Wide shot from the left side, low camera angle. Scientist holds the slime tenderly in the laboratory. Both full characters visible, laboratory equipment in the background.']
    requests = [dict(kind='image', name='speed-flux4b', modelKey='portrait', steps=4), dict(kind='image', name='speed-qwen21', modelKey='image21', steps=40), dict(kind='voice', name='speed-qwen06', model=SMALL_VOICE), dict(kind='voice', name='speed-qwen17', model=ALL_MODELS['voice_clone'])]
    reports = []
    env = {**os.environ, 'HF_HOME': str(root/'data/models')}
    env.pop('PYTORCH_ALLOC_CONF', None)
    env.pop('PYTORCH_CUDA_ALLOC_CONF', None)
    for i, req in enumerate(requests):
        progress(i/5, req['name'] + ' · 로딩·상주 생성 시간 비교')
        payload = {**req, 'folder': str(folder), 'references': [str(folder/a['portrait']) for a in actors], 'prompts': prompts, 'reference': str(folder/actor['voiceReference']), 'referenceText': actor['voiceReferenceText'], 'texts': ['너를 만났구나.', '드디어 성공했어. 이제 우리 함께 새로운 세상으로 나가 보자.']}
        task = folder/(req['name']+'-task.json')
        task.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
        executable = root/('voice-env' if req['kind']=='voice' else '.venv')/'bin/python'
        begin = time.perf_counter()
        with (folder/(req['name']+'.log')).open('w') as log:
            result = subprocess.run([str(executable), '-m', 'runtime.drama.speed_worker', '--request', str(task)], stdout=log, stderr=subprocess.STDOUT, env=env, timeout=1200)
        if result.returncode:
            report = {'name': req['name'], 'status': 'failed', 'error': (folder/(req['name']+'.log')).read_text(errors='replace')[-1800:]}
        else:
            report = json.loads((folder/(req['name']+'-report.json')).read_text())
            report.update(status='generated', processSeconds=round(time.perf_counter()-begin,3))
        reports.append(report)
        (folder/'speed-report.json').write_text(json.dumps({'reports':reports, 'complete':False},ensure_ascii=False,indent=2))
    voice_cases = [c for r in reports if r.get('kind')=='voice' for c in r.get('cases',[])]
    progress(.85, '동일한 기준 음성 · 한국어 대사·화자 유지 검사')
    metrics = measure_recordings(project, folder, voice_cases, 'speed-voice') if voice_cases else None
    report = {'report': 'speed-report.json', 'reports': reports, 'voiceMetrics': metrics, 'complete': True,
              'modelRevisions': {key: ALL_MODELS[key] for key in ['portrait','image21','voice_clone']}, 'smallVoiceModel': SMALL_VOICE,
              'referenceHashes': {a['id']: hashlib.sha256((folder/a['portrait']).read_bytes()).hexdigest() for a in actors},
              'voiceReferenceHash': hashlib.sha256((folder/actor['voiceReference']).read_bytes()).hexdigest(),
              'note': 'Two illustrative scenes and two Korean lines, one actor plus a creature. No universal quality ranking; animation identity requires visual review. Production model selections unchanged.'}
    (folder/'speed-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report
