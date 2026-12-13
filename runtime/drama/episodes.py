"""Episodes use independent scene histories and shared, copied cast reference versions."""
import copy,pathlib,shutil,time

def episode_context(source):
 return {'sourceEpisodeId':source['id'],'episodeNumber':source.get('episodeNumber',1),'synopsis':source.get('synopsis',''),
  'ending':[{k:s.get(k)for k in ['id','title','description','dialogue','actorIds']}for s in source.get('scenes',[])[-3:]],
  'continuityNotes':source.get('continuityNotes',''),'cast':[{k:a.get(k)for k in ['id','name','role','description','visualPrompt','voiceVersion','voiceReferenceHash','referenceHash','dialect']}for a in source.get('actors',[])]}

def copy_cast_files(store,source,target):
 actors=copy.deepcopy(source.get('actors',[]));files=set();src=store.root/source['id'];dst=store.root/target['id']
 def scan(v):
  if isinstance(v,dict):
   for value in v.values():scan(value)
  elif isinstance(v,list):
   for value in v:scan(value)
  elif isinstance(v,str)and pathlib.Path(v).name==v and pathlib.Path(v).suffix.lower()in ('.wav','.mp3','.png','.jpg','.webp') and(src/v).is_file():files.add(v)
 scan(actors)
 for name in files:
  if (src/name).resolve()!=(dst/name).resolve():shutil.copy2(src/name,dst/name)
 target['actors']=actors;target['castLocked']=bool(actors and all(a.get('portrait')for a in actors))
 return sorted(files)

def create_episode(store,source,token,scenario,season=None):
 root=source.get('seriesId',source['id']);same=[p for p in store.list(token)if p.get('seriesId',p['id'])==root]
 season=season or source.get('seasonNumber',1)
 number=max([p.get('episodeNumber',1)for p in same if p.get('seasonNumber',1)==season]or[0])+1
 p=store.create(token,scenario,source['genre']);files=copy_cast_files(store,source,p)
 from .series_bible import root_project
 registry=root_project(store,source)
 if registry.get('sharedCast'):
  catalog_source=store.get(registry['sharedCastSourceId'],token);previous=copy.deepcopy(p['actors'])
  files+=copy_cast_files(store,{**catalog_source,'actors':registry['sharedCast']},p)
  names={a['name']for a in p['actors']};ids={a['id']for a in p['actors']}
  for a in previous:
   if a['name']in names:continue
   while a['id']in ids:a['id']='new_'+a['id']
   ids.add(a['id']);p['actors'].append(a)
 actors=p['actors']
 p.update(seriesId=root,seriesTitle=source.get('seriesTitle',source['title']),episodeNumber=number,seasonNumber=season,previousEpisodeId=source['id'],
  title=f'{source.get("seriesTitle",source["title"])} · 시즌 {season} · {number}편',actors=actors,castLocked=bool(actors and all(a.get('portrait')for a in actors)),
  episodeContext=episode_context(source),productionVoiceModel=source.get('productionVoiceModel','fish_s2'),targetDuration=source.get('targetDuration',60),aspectRatio=source.get('aspectRatio','16:9'),visualStyle=source.get('visualStyle',''),productionVideoModel=source.get('productionVideoModel','auto'))
 store.put(p);return p,sorted(files)

def preserve_episode_cast(plan,source):
 """Keep exact IDs/reference versions for known characters; allow new characters."""
 known={a['name']:a for a in source.get('actors',[])};ids={a['id']for a in source.get('actors',[])};mapping={};result=copy.deepcopy(source.get('actors',[]))
 for actor in plan['actors']:
  old=known.get(actor['name'])
  if old:mapping[actor['id']]=old['id'];continue
  new=copy.deepcopy(actor);original=new['id']
  while new['id']in ids:new['id']='new_'+new['id']
  ids.add(new['id']);mapping[original]=new['id'];result.append(new)
 for scene in plan['scenes']:
  scene['actorIds']=list(dict.fromkeys(mapping.get(i,i)for i in scene['actorIds']))
  for line in scene.get('dialogueDirections',[]):line['actorId']=mapping.get(line['actorId'],line['actorId'])
 plan['actors']=result;return plan
