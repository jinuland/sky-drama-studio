"""Reviewed native AnyID multi-reference path; no generic LoRA-only shortcut."""
import hashlib,json,os,pathlib,shutil,subprocess,sys,time
import torch
from fractions import Fraction

ROOT=pathlib.Path(__file__).resolve().parents[2]
request=json.loads(pathlib.Path(sys.argv[1]).read_text());started=time.time()
models=json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())
adapter,base=models['anyid'],models['wan_native']
cache=pathlib.Path('/opt/dlami/nvme/scene-models')
def snapshot(spec):return cache/('models--'+spec['repo'].replace('/','--'))/'snapshots'/spec['revision']
vendor=ROOT/'vendors/AnyID';native=snapshot(base);lora=snapshot(adapter)
merged=pathlib.Path('/opt/dlami/nvme/scene-anyid-merged')/(adapter['revision'][:12]+'-'+base['revision'][:12]+'-'+adapter['codeRevision'][:12])
torch.set_num_threads(6);torch.backends.cuda.enable_cudnn_sdp(False)
env={**os.environ,'PYTHONPATH':str(vendor),'HF_HUB_OFFLINE':'1','HF_DEACTIVATE_ASYNC_LOAD':'1'}
env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
if not (merged/'.scene-ready').is_file():
    subprocess.run([sys.executable,str(vendor/'trainer/models/wan22/merge_lora.py'),
                    '--ckpt_dir',str(native),'--lora_path',str(lora),'--output_dir',str(merged),'--dtype','bf16'],
                   cwd=vendor,env=env,check=True,timeout=600)
    (merged/'.scene-ready').write_text(json.dumps({'adapter':adapter,'base':base}))

sys.path.insert(0,str(vendor));sys.path.insert(0,str(vendor/'trainer/models/wan22'))
sys.path.insert(0,str(pathlib.Path(__file__).parent))
import wan
from anyid_attention import reference_attention
# The original model imports flash_attention directly in several modules.
# Use one length-aware implementation consistently, without editing vendor files.
for name,module in list(sys.modules.items()):
    if name.startswith('wan.') and hasattr(module,'flash_attention'):
        module.flash_attention=reference_attention

import runpy
temporary=pathlib.Path(request['output']).with_suffix('')
temporary.mkdir(parents=True,exist_ok=True)
prompts=temporary/'prompts.json'
prompts.write_text(json.dumps([{'ref':[request['image'],request['portrait']],'prompt':request['prompt']}]))
sys.argv=['generate.py','--task','ti2v-5B','--size','1280*704','--ckpt_dir',str(native),'--merged_dit',str(merged),
          '--prompt',str(prompts),'--out_dir',str(temporary),'--frame_num','129',
          '--sample_steps',str(request.get('steps',50)),'--sample_guide_scale','4.0','--sample_shift','5.0',
          '--base_seed',str(request['seed']),'--convert_model_dtype','--offload_model','True']
os.chdir(vendor)
runpy.run_path(str(vendor/'trainer/models/wan22/generate.py'),run_name='__main__')
videos=list(temporary.glob('*.mp4'))
if len(videos)!=1:raise ValueError('AnyID did not return exactly one video.')
shutil.move(str(videos[0]),request['output'])
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',request['output']],text=True))
stream=next(s for s in probe['streams']if s['codec_type']=='video')
report={'model':adapter,'baseModel':base,'seconds':round(time.time()-started,2),'width':stream['width'],'height':stream['height'],
        'prompt':request['prompt'],
        'fps':float(Fraction(stream['avg_frame_rate'])),'frames':int(stream['nb_frames']),'duration':float(probe['format']['duration']),
        'steps':request.get('steps',50),'guidanceScale':4.0,'shift':5.0,'seed':request['seed'],'requestedFramesIncludingReferences':129,
        'attentionBackend':'PyTorch SDPA, one sample, per-sequence key lengths retained','precision':'BF16 merged adapter',
        'conditionMode':'scene primary reference and casting auxiliary reference, generated first frame',
        'references':{pathlib.Path(request[k]).name:hashlib.sha256(pathlib.Path(request[k]).read_bytes()).hexdigest()for k in ['image','portrait']}}
pathlib.Path(request['output']+'.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False),flush=True)
