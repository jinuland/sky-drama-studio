"""CPU word timestamps from the same pinned ASR model as dialogue checks."""
import argparse,json,pathlib,os,hashlib
import numpy as np
import torch
from scipy.io import wavfile
from scipy.signal import resample_poly
from math import gcd
from transformers import WhisperProcessor,WhisperForConditionalGeneration,pipeline
from huggingface_hub.constants import HF_HUB_CACHE
from native_timing import align_turns
p=argparse.ArgumentParser();p.add_argument('--request',required=True);a=p.parse_args();request=json.loads(pathlib.Path(a.request).read_text())
spec=json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())['asr_metric'];directory=pathlib.Path(HF_HUB_CACHE)/('models--'+spec['repo'].replace('/','--'))/'snapshots'/spec['revision']
torch.set_num_threads(6)
processor=WhisperProcessor.from_pretrained(directory,local_files_only=True)
model=WhisperForConditionalGeneration.from_pretrained(directory,local_files_only=True,torch_dtype=torch.float32,attn_implementation='eager').eval()
transcriber=pipeline('automatic-speech-recognition',model=model,tokenizer=processor.tokenizer,feature_extractor=processor.feature_extractor,device=-1)
reports=[]
for case in request['cases']:
 try:
  rate,samples=wavfile.read(case['audio'])
  if np.issubdtype(samples.dtype,np.integer):samples=samples.astype('float32')/np.iinfo(samples.dtype).max
  if samples.ndim>1:samples=samples.mean(axis=1)
  samples=np.asarray(samples,dtype='float32')
  if rate!=16000:
   factor=gcd(rate,16000);samples=resample_poly(samples,16000//factor,rate//factor)
  output=transcriber({'raw':samples,'sampling_rate':16000},return_timestamps='word',generate_kwargs={'language':'korean','task':'transcribe','max_new_tokens':128})
  timing=align_turns(case['turns'],output['chunks']);timing.update(words=output['chunks'],sourceVideo=case.get('video'),sourceAudioSHA256=hashlib.sha256(pathlib.Path(case['audio']).read_bytes()).hexdigest(),asrModel=spec,precision='CPU FP32')
  reports.append({'id':case['id'],**timing})
 except Exception as e:reports.append({'id':case['id'],'status':'review','error':str(e)})
pathlib.Path(request['output']).write_text(json.dumps({'cases':reports},ensure_ascii=False,indent=2))
print(json.dumps(reports,ensure_ascii=False),flush=True)
