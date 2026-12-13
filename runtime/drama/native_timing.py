"""Bind actual generated speech timestamps to expected turns, never to conditioning timing."""
import difflib,re,unicodedata

def normalized(text):return re.sub(r'[^0-9a-z가-힣]','',unicodedata.normalize('NFC',text).lower())
def edit_distance(a,b):
 row=list(range(len(b)+1))
 for i,x in enumerate(a,1):
  nxt=[i]
  for j,y in enumerate(b,1):nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(x!=y)))
  row=nxt
 return row[-1]

def align_turns(turns,words):
 expected=''.join(normalized(t['text'])for t in turns);actual=''.join(normalized(w['text'])for w in words)
 cer=edit_distance(expected,actual)/max(1,len(expected))
 if not expected or cer>.15:raise ValueError('Native speech differs from the requested dialogue; timestamps were not forced onto it')
 mapping={}
 for op,a,b,c,d in difflib.SequenceMatcher(None,expected,actual,autojunk=False).get_opcodes():
  if op=='equal':mapping.update({a+i:c+i for i in range(b-a)})
  elif op=='replace'and d>c:
   mapping.update({i:min(d-1,c+int((i-a)*(d-c)/max(1,b-a)))for i in range(a,b)})
 indexed=[];cursor=0
 for w in words:
  n=len(normalized(w['text']));indexed.append((cursor,cursor+n,w));cursor+=n
 result=[];cursor=0
 for t in turns:
  n=len(normalized(t['text']));indices=[mapping[i]for i in range(cursor,cursor+n)if i in mapping];cursor+=n
  if not indices:raise ValueError('Missing native dialogue turn')
  selected=[w for a,b,w in indexed if a<=max(indices)and b>min(indices)]
  if not selected or any(w.get('timestamp')is None or None in w['timestamp']for w in selected):raise ValueError('Native word timestamp unavailable')
  start=min(w['timestamp'][0]for w in selected);end=max(w['timestamp'][1]for w in selected)
  if end<=start:raise ValueError('Invalid native dialogue interval')
  result.append({'actorId':t['actorId'],'text':t['text'],'start':round(start,4),'duration':round(end-start,4)})
 return {'status':'aligned','turns':result,'normalizedKoreanCER':round(cer,5),'transcript':''.join(w['text']for w in words),'method':'Whisper word timestamps matched to expected turn boundaries; not lip-sync validation'}

def measure(project,scene,folder,video,speech,turns):
 import json,pathlib,subprocess,os,hashlib
 folder=pathlib.Path(folder);root=pathlib.Path(__file__).resolve().parents[2]
 report=folder/(pathlib.Path(speech).stem+'-native-timing.json')
 digest=hashlib.sha256((folder/speech).read_bytes()).hexdigest()
 if report.exists():
  old=json.loads(report.read_text())
  if old.get('status')=='aligned'and old.get('sourceVideo')==video and old.get('sourceAudioSHA256')==digest:return old
 request=report.with_name(report.stem+'-request.json');output=report.with_name(report.stem+'-batch.json')
 request.write_text(json.dumps({'cases':[{'id':scene['id'],'video':video,'audio':str(folder/speech),'turns':turns}],'output':str(output)},ensure_ascii=False))
 env={**os.environ,'HF_HOME':str(root/'data/models')};env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
 with report.with_suffix('.log').open('w')as log:
  subprocess.run([str(root/'.venv/bin/python'),str(pathlib.Path(__file__).with_name('native_timing_worker.py')),'--request',str(request)],env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=600)
 value=json.loads(output.read_text())['cases'][0];value['report']=report.name;report.write_text(json.dumps(value,ensure_ascii=False,indent=2));return value
