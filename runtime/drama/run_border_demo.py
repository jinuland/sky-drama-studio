"""Finite serial GPU production; independently runs alongside HTTP and CPU UI work."""
import argparse,json,pathlib,time,shutil
from .store import Store
p=argparse.ArgumentParser();p.add_argument('--project',required=True);p.add_argument('--phase',choices=['pilot','film'],default='pilot');args=p.parse_args()
s=Store('/opt/scene-studio/data');status=pathlib.Path('/opt/scene-evaluation/border-production-status.json');deadline=time.time()+4*3600

def record(**values):
 values.update(project=args.project,phase=args.phase,updated=time.time());tmp=status.with_suffix('.tmp');tmp.write_text(json.dumps(values,ensure_ascii=False,indent=2));tmp.replace(status)
def wait(job):
 while time.time()<deadline:
  row=next(j for j in s.jobs(args.project)if j['id']==job);record(job=job,state=row['state'],message=row.get('message'))
  if row['state']=='done':return
  if row['state']=='failed':raise RuntimeError(row.get('message','Generation failed'))
  time.sleep(5)
 raise TimeoutError('Bounded production run expired')
def submit(kind,target='',**options):
 while s.busy(args.project):
  active=next(j for j in s.jobs(args.project)if j['state']in ('queued','running'));wait(active['id'])
 if shutil.disk_usage(s.root).free<15*1024**3:raise RuntimeError('Root storage reserve below 15GiB; no new generation submitted')
 job=s.enqueue(args.project,kind,target,{'productionPhase':args.phase,**options});wait(job)
try:
 for j in s.jobs(args.project):
  if j['state']in ('queued','running'):wait(j['id'])
 project=s.get(args.project)
 if any(not a.get('portrait')for a in project['actors']):submit('cast')
 if not next(x for x in s.get(args.project)['scenes']if x['id']=='s4').get('image'):submit('image','s4',imageModel='image21')
 if not next(x for x in s.get(args.project)['scenes']if x['id']=='s4').get('video'):submit('video','s4',videoModel='auto',sceneRoutes={'s4':'fasth3'},mode='quality',acceptReview=True)
 if args.phase=='pilot':record(state='pilot_ready',message='Vertical North Korean dialogue pilot generated; review before full production.')
 else:
  if any(not x.get('image')for x in s.get(args.project)['scenes']):submit('storyboard',imageModel='image21')
  for scene in s.get(args.project)['scenes']:
   if not scene.get('video'):submit('video',scene['id'],videoModel='auto',sceneRoutes={scene['id']:'fasth3'},mode='quality',acceptReview=True)
  record(state='clips_ready',message='All original clips are saved. Review and assemble explicitly; no automatic review override for export.')
except Exception as exc:
 record(state='failed',message=type(exc).__name__+': '+str(exc)[:600]);raise
