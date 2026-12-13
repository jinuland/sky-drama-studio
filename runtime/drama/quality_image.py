"""Immutable image A/B cases; existing exact Qwen baseline can be reused with provenance."""
import hashlib,json,os,pathlib,subprocess,time,uuid
from PIL import Image
from .prompting import image_prompt
from .inference import ALL_MODELS

def run_image_case(project,scene,model,folder,checker,progress,save):
 if model not in ('image21','image','portrait'):raise ValueError('Unknown image quality model')
 actors=[a for a in project['actors']if a['id']in scene['actorIds']];assembled=image_prompt(scene,actors);prefix=scene['id']+'-image-quality-'+model+'-'+uuid.uuid4().hex[:8]
 row={'modelKey':model,'kind':'image','sceneId':scene['id'],'status':'running','repo':ALL_MODELS[model]['repo'],'revision':ALL_MODELS[model]['revision'],'seed':scene['seed'],
  'referenceSHA256':{a['id']:hashlib.sha256((folder/a['portrait']).read_bytes()).hexdigest()for a in actors},'promptAudit':assembled}
 project.setdefault('qualityStudy',{}).setdefault('cases',[]).append(row);save(project);started=time.monotonic()
 try:
  old=scene.get('imageMeta',{})
  if scene.get('image')and old.get('model',{}).get('revision')==row['revision']and old.get('seed')==scene['seed']and old.get('promptAudit')==assembled:
   row.update(image=scene['image'],faceCheck=scene.get('imageCheck'),seconds=old.get('seconds'),reusedOriginal=True)
  else:
   image=prefix+'.png';request={'modelKey':model,'scene':scene,'actors':actors,'references':[str(folder/a['portrait'])for a in actors],'output':str(folder/image)}
   task=folder/(prefix+'-request.json');task.write_text(json.dumps(request,ensure_ascii=False,indent=2));progress(.1,model+' · 같은 배우·장면 이미지 비교')
   env={**os.environ};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
   with (folder/(prefix+'.log')).open('w')as log:subprocess.run([os.sys.executable,'-m','runtime.drama.quality_image_worker',str(task)],env=env,cwd=pathlib.Path(__file__).resolve().parents[2],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
   check=checker.check({a['id']:Image.open(folder/a['portrait']).convert('RGB')for a in actors},Image.open(folder/image).convert('RGB'))
   row.update(image=image,faceCheck=check,seconds=round(time.monotonic()-started,2),reusedOriginal=False)
  row.update(status='generated',imageSHA256=hashlib.sha256((folder/row['image']).read_bytes()).hexdigest())
 except Exception as e:row.update(status='failed',error=type(e).__name__+': '+str(e)[:400]);raise
 finally:save(project)
 return list(dict.fromkeys([row['image'],*[p.name for p in folder.glob(prefix+'*')if p.is_file()]]))
