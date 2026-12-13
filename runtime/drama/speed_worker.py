"""Controlled preview benchmarks; never changes the selected production models."""
import argparse
import json
import os
import pathlib
import time

START = time.perf_counter()
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD', '1')
p = argparse.ArgumentParser()
p.add_argument('--request', required=True)
args = p.parse_args()
request = json.loads(pathlib.Path(args.request).read_text())
folder = pathlib.Path(request['folder'])
import torch
torch.set_num_threads(6)
torch.backends.cuda.enable_cudnn_sdp(False)

def now():
    torch.cuda.synchronize()
    return time.perf_counter()

rows = []
imports = now() - START
load_start = now()
if request['kind'] == 'voice':
    from huggingface_hub import snapshot_download
    from qwen_tts import Qwen3TTSModel
    import soundfile as sf
    spec = request['model']
    directory = snapshot_download(spec['repo'], revision=spec['revision'])
    download_end = now()
    model = Qwen3TTSModel.from_pretrained(directory, device_map='cuda:0', dtype=torch.bfloat16, attn_implementation='sdpa')
    loaded = now()
    conditioning = model.create_voice_clone_prompt(ref_audio=request['reference'], ref_text=request['referenceText'], x_vector_only_mode=False)
    conditioned = now()
    for i, text in enumerate(request['texts']):
        torch.manual_seed(4217)
        begin = now()
        wavs, sr = model.generate_voice_clone(text=text, language='Korean', voice_clone_prompt=conditioning, max_new_tokens=600)
        end = now()
        name = request['name'] + '-' + str(i) + '.wav'
        sf.write(folder / name, wavs[0], sr, subtype='PCM_16')
        duration = len(wavs[0]) / sr
        rows.append({'audio': name, 'text': text, 'actorId': 'a1', 'synthesisSeconds': round(end-begin, 3), 'duration': round(duration, 3), 'RTF': round((end-begin)/duration, 3)})
    timings = {'importSeconds': imports, 'resolveDownloadSeconds': download_end-load_start, 'loadSeconds': loaded-download_end, 'conditioningSeconds': conditioned-loaded}
else:
    from PIL import Image
    from runtime.drama.inference import LocalInference
    engine = LocalInference()
    model = engine.load(request['modelKey'], lambda *a: None)
    loaded = now()
    refs = [Image.open(path).convert('RGB') for path in request['references']]
    for i, prompt in enumerate(request['prompts']):
        begin = now()
        options = dict(image=refs, prompt=prompt, width=1024, height=576, num_inference_steps=request['steps'], generator=torch.Generator('cuda').manual_seed(4217))
        if request['modelKey'] == 'portrait': options['guidance_scale'] = 1.0
        else: options['true_cfg_scale'] = 1.0
        result = model(**options).images[0]
        end = now()
        name = request['name'] + '-' + str(i) + '.png'
        result.save(folder / name)
        rows.append({'image': name, 'generationSeconds': round(end-begin, 3), 'prompt': prompt, 'steps': request['steps'], 'width': 1024, 'height': 576})
    timings = {'importSeconds': imports, 'loadSeconds': loaded-load_start}
report = {'kind': request['kind'], 'name': request['name'], 'model': request.get('model', request.get('modelKey')), 'timings': {k: round(v,3) for k,v in timings.items()}, 'cases': rows, 'workerSeconds': round(now()-START, 3), 'peakVRAMGiB': round(torch.cuda.max_memory_allocated()/1024**3, 3), 'note': 'One model process, sequential cases, conditioning reused. The second case uses a resident model. This is not cold-disk timing.'}
(folder / (request['name'] + '-report.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2))
