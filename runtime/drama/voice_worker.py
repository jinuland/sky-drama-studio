"""Isolated Qwen/MOSS voice design and cloning CLI with local, pinned models."""
import argparse, json, pathlib, time, os
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD', '1')
import numpy as np
import soundfile as sf
import torch
from huggingface_hub.constants import HF_HUB_CACHE

p = argparse.ArgumentParser(); p.add_argument('--request', required=True); a = p.parse_args()
request = json.loads(pathlib.Path(a.request).read_text())
from gpu_lease import acquire
_gpu_lease=acquire()
models = json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())
torch.set_num_threads(6)
torch.backends.cuda.enable_cudnn_sdp(False)
started = time.time()

def snapshot(role):
    model = models[role]
    directory = pathlib.Path(HF_HUB_CACHE) / ('models--' + model['repo'].replace('/', '--')) / 'snapshots' / model['revision']
    if not directory.is_dir(): raise FileNotFoundError('Pinned voice model is not cached')
    buffer = bytearray(16*1024*1024)
    for file in pathlib.Path(directory).rglob('*.safetensors'):
        with file.open('rb', buffering=0) as stream:
            while stream.readinto(buffer): pass
    return str(directory)

kind = request['kind']
if kind in ['design', 'clone', 'clone_small']:
    from qwen_tts import Qwen3TTSModel
    role = 'voice_design' if kind == 'design' else 'voice_clone_small' if kind == 'clone_small' else 'voice_clone'
    model = Qwen3TTSModel.from_pretrained(snapshot(role), device_map='cuda:0', dtype=torch.bfloat16, attn_implementation='sdpa')
    if kind == 'design':
        wavs, sr = model.generate_voice_design(text=request['text'], language='Korean', instruct=request['instruct'], max_new_tokens=800)
    else:
        clone_prompt = model.create_voice_clone_prompt(ref_audio=request['reference'], ref_text=request['referenceText'], x_vector_only_mode=False)
        wavs, sr = model.generate_voice_clone(text=request['text'], language='Korean', voice_clone_prompt=clone_prompt, max_new_tokens=600)
    audio = wavs[0]
elif kind == 'moss':
    from transformers import AutoModel, AutoProcessor
    role = 'moss_voice'; directory = snapshot(role)
    # The repository code is pinned and reviewed before using this candidate.
    processor = AutoProcessor.from_pretrained(directory, trust_remote_code=True, codec_path=snapshot('moss_codec'))
    processor.audio_tokenizer = processor.audio_tokenizer.to('cuda')
    model = AutoModel.from_pretrained(directory, trust_remote_code=True, torch_dtype=torch.bfloat16, attn_implementation='sdpa').to('cuda').eval()
    message = processor.build_user_message(text=request['text'], language='Korean', reference=[request['reference']])
    inputs = processor([[message]], mode='generation')
    with torch.inference_mode():
        output = model.generate(input_ids=inputs['input_ids'].to('cuda'), attention_mask=inputs['attention_mask'].to('cuda'), max_new_tokens=600)
    result = processor.decode(output)
    # Validate the exact return schema against the upstream example in testing.
    message = result[0]
    audio = message.audio_codes_list[0]
    sr = processor.model_config.sampling_rate if hasattr(processor, 'model_config') else 24000
else: raise ValueError('Unknown voice task')
if torch.is_tensor(audio): audio = audio.detach().cpu().float().numpy()
audio = np.asarray(audio, dtype=np.float32).squeeze()
if audio.ndim != 1 or not np.isfinite(audio).all() or len(audio) < sr * 0.3: raise ValueError('Invalid synthesized audio')
sf.write(request['output'], audio, sr, subtype='PCM_16')
report = {'model': models[role], 'kind': kind, 'text': request['text'], 'duration': round(len(audio)/sr, 3), 'sampleRate': sr, 'performance':request.get('performance',{}),'performanceApplied':False,'performanceNote':'This clone path has no connected per-line emotion control.','seconds': round(time.time()-started, 2), 'reference': pathlib.Path(request['reference']).name if request.get('reference') else None}
pathlib.Path(request['output'] + '.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False))
