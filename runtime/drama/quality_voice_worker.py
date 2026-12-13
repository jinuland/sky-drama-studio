"""Pinned MOSS-TTSD native two-speaker trial; original waveform is never trimmed."""
import json,pathlib,sys,time,os
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD','1')
request=json.loads(pathlib.Path(sys.argv[1]).read_text());started=time.monotonic()
import torch,torchaudio,soundfile as sf
from transformers import AutoModel,AutoProcessor
torch.set_num_threads(4);torch.manual_seed(request['seed']);torch.backends.cuda.enable_cudnn_sdp(False)
processor=AutoProcessor.from_pretrained(request['snapshot'],trust_remote_code=True,local_files_only=True,codec_path=request['codec'])
processor.audio_tokenizer=processor.audio_tokenizer.to('cuda')
model=AutoModel.from_pretrained(request['snapshot'],trust_remote_code=True,local_files_only=True,attn_implementation='sdpa',torch_dtype=torch.bfloat16).to('cuda').eval()
rate=int(processor.model_config.sampling_rate);waves=[]
for actor in request['speakers']:
 wave,sr=torchaudio.load(actor['reference']);wave=wave.mean(dim=0,keepdim=True)
 if sr!=rate:wave=torchaudio.functional.resample(wave,sr,rate)
 waves.append(wave)
references=processor.encode_audios_from_wav(waves,sampling_rate=rate)
prompt_audio=processor.encode_audios_from_wav([torch.cat(waves,dim=-1)],sampling_rate=rate)[0]
ids={a['id']:i+1 for i,a in enumerate(request['speakers'])}
text=' '.join(f'[S{i+1}] {a["referenceText"]}'for i,a in enumerate(request['speakers']))+' '+' '.join(f'[S{ids[t["actorId"]]}] {t["text"]}'for t in request['turns'])
conversation=[[processor.build_user_message(text=text,reference=references),processor.build_assistant_message(audio_codes_list=[prompt_audio])]]
batch=processor(conversation,mode='continuation')
with torch.inference_mode():output=model.generate(input_ids=batch['input_ids'].to('cuda'),attention_mask=batch['attention_mask'].to('cuda'),max_new_tokens=1400)
messages=processor.decode(output);audio=messages[0].audio_codes_list[0].detach().cpu().float().numpy().squeeze()
import numpy as np
if audio.ndim!=1 or not np.isfinite(audio).all()or len(audio)<rate*.2:raise ValueError('Invalid native dialogue audio')
sf.write(request['output'],audio,rate,subtype='PCM_16')
pathlib.Path(request['output']+'.json').write_text(json.dumps({'duration':len(audio)/rate,'sampleRate':rate,'seconds':round(time.monotonic()-started,2),'mode':'official native continuation with two cloned speakers','maxNewTokens':1400,'turns':request['turns']}))
