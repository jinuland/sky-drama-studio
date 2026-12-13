"""Main-thread-only CUDA process for one queued inference call."""
import json, os, pathlib, sys, traceback
import numpy as np
from PIL import Image
from .inference import LocalInference

request = json.loads(pathlib.Path(sys.argv[1]).read_text())
folder = pathlib.Path(request['folder']); payload = request['payload']; task = request['task']
os.environ['SCENE_TASK_DIR'] = str(folder)
def progress(value, message):
    temporary = folder / 'progress.tmp'
    temporary.write_text(json.dumps({'value': value, 'message': message}, ensure_ascii=False))
    temporary.replace(folder / 'progress.json')

try:
    from .gpu_lease import acquire
    _gpu_lease = acquire()
    engine = LocalInference()
    images = [Image.open(folder / f'input-{i}.png').convert('RGB') for i in range(request['inputCount'])]
    if task == 'plan':
        result = engine.plan(payload['scenario'], payload['genre'], progress, payload.get('model_kind', 'planner'))
        (folder / 'result.json').write_text(json.dumps(result, ensure_ascii=False))
    elif task == 'direction':
        result = engine.direct(payload['scene'],payload['actors'],payload['instruction'],progress,payload['model_kind'],story_context=payload.get('story_context'))
        (folder/'result.json').write_text(json.dumps(result,ensure_ascii=False))
    elif task == 'portrait': engine.portrait(payload['actor'], progress).save(folder / 'result.png')
    elif task == 'scene': engine.scene(payload['scene'], payload['actors'], images, payload['seed'], progress, payload['model_kind']).save(folder / 'result.png')
    elif task == 'video':
        frames, metadata = engine.video(payload['scene'], images[0], payload['mode'], progress, payload['model_kind'])
        if isinstance(frames[0], Image.Image): frames = np.stack([np.asarray(f).astype('float16') / 255 for f in frames])
        np.save(folder / 'frames.npy', np.asarray(frames, dtype='float16'))
        (folder / 'result.json').write_text(json.dumps(metadata, ensure_ascii=False))
    else: raise ValueError('Unknown inference task')
    progress(1.0, '모델 생성 완료')
except Exception as e:
    if task=='plan':
        from .planner_diagnostics import record_failure
        try:record_failure(folder,e)
        except Exception:traceback.print_exc()
    (folder / 'error.json').write_text(json.dumps({'error': str(e)[:800]}, ensure_ascii=False))
    traceback.print_exc(); sys.exit(1)
