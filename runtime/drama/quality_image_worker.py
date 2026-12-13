"""Image comparison subprocess, keeping the same actor references and scene prompt."""
import json,pathlib,sys,time
from PIL import Image
from .inference import LocalInference
from .prompting import image_prompt
request=json.loads(pathlib.Path(sys.argv[1]).read_text());started=time.monotonic()
engine=LocalInference();kind=request['modelKey'];scene=request['scene'];actors=request['actors'];refs=[Image.open(p).convert('RGB')for p in request['references']]
def progress(value,message):pass
if kind=='portrait':
 import torch
 pipe=engine.load('portrait',progress);assembled=image_prompt(scene,actors)
 image=pipe(image=refs or None,prompt=assembled['prompt'],width=1024,height=576,num_inference_steps=4,guidance_scale=1.0,generator=torch.Generator('cuda').manual_seed(scene['seed'])).images[0]
else:image=engine.scene(scene,actors,refs,scene['seed'],progress,kind)
image.save(request['output'])
pathlib.Path(request['output']+'.json').write_text(json.dumps({'seconds':round(time.monotonic()-started,2),'modelKey':kind,'seed':scene['seed'],'promptAudit':image_prompt(scene,actors)},ensure_ascii=False,indent=2))
