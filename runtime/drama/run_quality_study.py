"""Finite comparison batch; submit one serialized GPU case at a time, never restart service."""
import argparse,json,pathlib,time,shutil
from .store import Store
from .quality_benchmark import MODEL_REPOS,download_states,EVAL
p=argparse.ArgumentParser();p.add_argument('--project',required=True);p.add_argument('--timeout-hours',type=float,default=12);a=p.parse_args()
store=Store('/opt/scene-studio/data');statusfile=EVAL/'study-runner-status.json'
# Keep the scope explicit: two fixed tasks, plus a native two-speaker voice comparison.
tasks=[('quality_verify_dialogue','s2','whole_dialogue'),('quality_case','s1','fasth3_reference'),
 *[('quality_image_case',sid,m)for m in ['image21','image','portrait']for sid in ['s1','s2']],
 *[('quality_voice_case','s2',m)for m in ['voice_clone','voice_clone_small','moss_voice','fish_s2','fish_drama3']],
 *[('quality_case',sid,m)for m in ['wan_vace14','hunyuan_custom','wan_i2v14','hunyuan15_i2v']for sid in ['s1','s2']],
 ('quality_voice_case','s2','moss_ttsd'),('quality_case','s1','kandinsky6'),('quality_case','s2','kandinsky6'),('quality_case','s2','minimax_h3_reference'),('quality_case','s1','minimax_h3_reference')]
started=time.time()
while time.time()-started<a.timeout_hours*3600:
 jobs=store.jobs(a.project);busy=any(j['state']in ('queued','running')for j in jobs);states=download_states();remaining=[];attempted=[]
 for kind,sid,model in tasks:
  matching=[j for j in jobs if j['kind']==kind and j['target']==sid and(j.get('options',{}).get('studyCase')==model)]
  retryable=bool(matching and len(matching)<2 and matching[-1]['state']=='failed'and any(t in str(matching[-1].get('error',''))for t in ['No space left','ffmpeg','TimeoutExpired']))
  if retryable:matching=[]
  if matching:attempted.append({'kind':kind,'scene':sid,'model':model,'job':matching[-1]['id'],'state':matching[-1]['state']});continue
  repo=MODEL_REPOS.get(model,'OpenMOSS-Team/MOSS-TTSD-v1.0'if model=='moss_ttsd'else None)
  ready=(repo is None or model in ('fasth3_reference','minimax_h3_reference','kandinsky6')or states.get(repo,{}).get('status')=='downloaded_not_tested')
  if model=='hunyuan_custom':ready=ready and(EVAL/'hunyuan-env-ready').exists()
  remaining.append({'kind':kind,'scene':sid,'model':model,'ready':ready,'downloadState':states.get(repo,{}).get('status')})
 storage_free=shutil.disk_usage(store.root).free;storage_ready=storage_free>=15*1024**3
 status={'storageFreeBytes':storage_free,'storageReady':storage_ready,'project':a.project,'started':started,'updated':time.time(),'attempted':attempted,'remaining':remaining,'active':busy,'paused':(EVAL/'pause-benchmark').exists(),'complete':not remaining and not busy}
 temp=statusfile.with_suffix('.tmp');temp.write_text(json.dumps(status,indent=2));temp.replace(statusfile)
 if status['complete']:break
 if not busy and not status['paused'] and storage_ready:
  eligible=next((t for t in remaining if t['ready']),None)
  if eligible:
   opts={'studyCase':eligible['model'],'modelKey':eligible['model'],'videoModel':'kandinsky6','mode':'quality','acceptReview':True}
   try:store.enqueue(a.project,eligible['kind'],eligible['scene'],opts)
   except ValueError:pass
 time.sleep(5)
else:
 status.update(complete=False,stopped='bounded_batch_timeout');statusfile.write_text(json.dumps(status,indent=2))
