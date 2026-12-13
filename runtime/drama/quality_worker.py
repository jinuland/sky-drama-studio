"""Isolated official Diffusers baselines for the non-explicit drama quality study."""
import json,os,pathlib,sys,time
request=json.loads(pathlib.Path(sys.argv[1]).read_text());out=pathlib.Path(request['output']);started=time.monotonic()
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD','1')
import torch
from PIL import Image
from diffusers.utils import export_to_video
kind=request['kind'];snapshot=request['snapshot']
if kind=='wan_vace14':
 from diffusers import WanVACEPipeline
 pipe=WanVACEPipeline.from_pretrained(snapshot,torch_dtype=torch.bfloat16,local_files_only=True)
elif kind=='wan_i2v14':
 from diffusers import WanImageToVideoPipeline
 pipe=WanImageToVideoPipeline.from_pretrained(snapshot,torch_dtype=torch.bfloat16,local_files_only=True)
elif kind=='hunyuan15_i2v':
 from diffusers import HunyuanVideo15ImageToVideoPipeline
 pipe=HunyuanVideo15ImageToVideoPipeline.from_pretrained(snapshot,torch_dtype=torch.bfloat16,local_files_only=True)
else:raise ValueError('Unknown isolated baseline')
pipe.enable_model_cpu_offload();pipe.vae.enable_tiling()
width,height,frames,steps=896,512,121,40
image=Image.open(request['image']).convert('RGB').resize((width,height))
kwargs={'prompt':request['prompt'],'negative_prompt':'changing identity, duplicate person, deformed face, watermark, subtitles','height':height,'width':width,'num_frames':frames,'num_inference_steps':steps,'guidance_scale':5.0,'generator':torch.Generator('cuda').manual_seed(request['seed'])}
if kind=='hunyuan15_i2v':
 kwargs.update(image=image,num_inference_steps=50)
 for key in ['height','width','guidance_scale']:kwargs.pop(key,None)
elif kind=='wan_vace14':
 kwargs.update(video=[image]+[Image.new('RGB',(width,height))for _ in range(frames-1)],mask=[Image.new('L',(width,height),0)]+[Image.new('L',(width,height),255)for _ in range(frames-1)],reference_images=[Image.open(p).convert('RGB')for p in request['portraits']])
else:kwargs.update(image=image,guidance_scale_2=5.0)
import inspect
# Match the installed public API, without silently dropping conditions.
if 'mask'in kwargs:
 sig=inspect.signature(pipe.__call__)
 if 'mask_video'in sig.parameters:kwargs['mask_video']=kwargs.pop('mask')
 elif 'mask'not in sig.parameters:raise ValueError('This VACE runtime does not expose a video-mask condition')
with torch.inference_mode():result=pipe(**kwargs).frames[0]
if hasattr(result[0],'shape'):height,width=result[0].shape[:2]
else:width,height=result[0].size
frames=len(result);steps=kwargs['num_inference_steps']
export_to_video(result,str(out),fps=24,quality=8)
meta={'kind':kind,'width':width,'height':height,'frames':frames,'fps':24,'steps':steps,'seed':request['seed'],'totalSeconds':round(time.monotonic()-started,2),'maxAllocatedVRAMGB':round(torch.cuda.max_memory_allocated()/1e9,3),'conditions':{'firstFrame':True,'actorReferenceImages':len(request['portraits'])if kind=='wan_vace14'else 0},'dtype':'BF16 with component CPU offload'}
out.with_suffix('.json').write_text(json.dumps(meta,indent=2))
