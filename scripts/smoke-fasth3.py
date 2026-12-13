#!/usr/bin/env python3
"""Generate and technically verify a short native A/V before exposing FastH3."""
import argparse,array,json,math,os,pathlib,subprocess,time
ROOT=pathlib.Path('/opt/scene-studio')
p=argparse.ArgumentParser();p.add_argument('--image',required=True);a=p.parse_args()
image=pathlib.Path(a.image).resolve()
if not image.is_file():p.error('Supply a consented fictional-character reference image on this machine')
data=pathlib.Path(os.environ.get('SCENE_DATA',ROOT/'.runtime/drama-data'));data.mkdir(parents=True,exist_ok=True)
(data/'fasth3-tested.json').unlink(missing_ok=True)
folder=ROOT/'.runtime/smoke-fasth3';folder.mkdir(parents=True,exist_ok=True);video=folder/'trial.mp4'
request={'images':[str(image)],'prompt':'A single continuous shot. The character smiles and says in Korean: 안녕하세요. 오늘의 이야기를 시작할게요. Quiet room ambience, no music.','frames':124,'width':512,'height':288,'seed':42,'output':str(video),'modelKey':'fasth3'}
task=folder/'request.json';task.write_text(json.dumps(request,ensure_ascii=False))
env=os.environ.copy();env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
subprocess.run([str(ROOT/'fasth3-env/bin/python'),str(ROOT/'runtime/drama/fasth3_worker.py'),str(task)],check=True,cwd=ROOT,env=env)
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(video)]))
if not {'video','audio'}<={s['codec_type']for s in probe['streams']}or float(probe['format']['duration'])<4:raise RuntimeError('Missing native A/V or short output')
subprocess.run(['ffmpeg','-v','error','-i',str(video),'-f','null','-'],check=True)
raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(video),'-map','0:a:0','-ac','1','-ar','16000','-f','f32le','-'])
samples=array.array('f');samples.frombytes(raw)
rms=math.sqrt(sum(float(v)**2 for v in samples)/max(1,len(samples)))
if not math.isfinite(rms) or rms<0.0001:raise RuntimeError('Native audio is missing or effectively silent')
meta=json.loads(pathlib.Path(str(video)+'.json').read_text());spec=json.loads((ROOT/'runtime/drama/fasth3.json').read_text())
if not meta.get('nativeAudio')or meta['model']['revision']!=spec['revision']:raise RuntimeError('Model revision/native audio mismatch')
report={'ready':True,'revision':spec['revision'],'checkedAt':time.time(),'technicalChecks':['actual generation','video/audio streams','full decode','non-silent native audio'],'qualityReview':'pending: listen, check words, voice identity, lips and faces','trial':str(video),'seconds':meta['totalSeconds'],'audioRms':rms,'torch':meta['torch'],'gpu':meta['cudaDevice']}
data=pathlib.Path(os.environ.get('SCENE_DATA',ROOT/'.runtime/drama-data'));data.mkdir(parents=True,exist_ok=True)
marker=data/'fasth3-tested.json';temporary=marker.with_suffix('.tmp');temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2));temporary.replace(marker);print(json.dumps(report,ensure_ascii=False,indent=2))
