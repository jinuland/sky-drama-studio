import json, os, pathlib, subprocess, uuid
ROOT=pathlib.Path(__file__).resolve().parents[2]

def upscale_video(scene,folder,scale,progress):
    source=scene.get('dubbedVideo') or scene.get('video')
    if not source:raise ValueError('먼저 장면 영상을 생성해 주세요.')
    name=f'{scene["id"]}-upscale-{uuid.uuid4().hex[:8]}.mp4'
    task=folder/name.replace('.mp4','-task.json')
    task.write_text(json.dumps({'input':str(folder/source),'output':str(folder/name),'scale':scale,'seed':scene['seed']}))
    env={**os.environ,'PYTHONUNBUFFERED':'1'};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
    progress(.05,'선택한 영상의 디테일을 높입니다. 첫 실행은 모델 준비와 컴파일에 시간이 걸립니다.')
    with (folder/name.replace('.mp4','.log')).open('w')as log:
        subprocess.run([str(ROOT/'.venv/bin/python'),str(pathlib.Path(__file__).with_name('upscale_worker.py')),str(task)],
                       env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=2700)
    return name,json.loads((folder/(name+'.json')).read_text())
