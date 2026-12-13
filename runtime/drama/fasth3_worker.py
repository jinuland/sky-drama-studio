"""Actual FastH3 Omni trial on the pinned native Comfy INT8 path.

The native Comfy attention path differs from FastVideo's sparse kernels. Record
that distinction and each timed stage rather than quoting another GPU's speed.
"""
import gc, hashlib, json, os, pathlib, subprocess, sys, time

ROOT = pathlib.Path('/opt/scene-studio')
spec = json.loads(pathlib.Path(__file__).with_name('fasth3.json').read_text())
request = json.loads(pathlib.Path(sys.argv[1]).read_text())
from gpu_lease import acquire
_gpu_lease=acquire()
frame_count = int(request.get('frames',124))
if frame_count < 90 or frame_count > 362 or frame_count % 17 != 5: raise ValueError('Invalid H3 frame grid or duration')
cache = pathlib.Path('/opt/dlami/nvme/scene-fasth3')
base_h3 = request.get('modelKey') == 'minimax_h3'
base_cache = pathlib.Path('/opt/dlami/nvme/scene-h3-base')
singularity = request.get('modelKey') == 'singularity_v2'
singularity_cache = pathlib.Path('/opt/scene-singularity-v2')
if base_h3:
    base_verified=json.loads((base_cache/'verified.json').read_text())
    spec={**{k:v for k,v in spec.items()if k!='files'},**base_verified}
if singularity:
    verified = json.loads((singularity_cache/'verified.json').read_text())
    assert verified['revision'] == '1259cf16cd0b655ba691a32fb46a409142762972'
    spec = {**{k:v for k,v in spec.items()if k!='files'}, **verified, 'adapter': 'drbaph/MiniMax-H3-Turbo-Lora-ComfyUI', 'adapterRevision':'bb2bc497cbaca89dadd0bcf1856eed4f8275be20'}
assert (cache / 'verified.json').exists(), 'Run bootstrap_fasth3 first'
assert json.loads((cache/'verified.json').read_text())['revision']==json.loads(pathlib.Path(__file__).with_name('fasth3.json').read_text())['revision'], 'FastH3 cache revision changed; verify weights first'
sys.path.insert(0, str(ROOT / 'vendors' / ('ComfyUI-' + spec['runtimeRevision'])))
sys.argv = [sys.argv[0]]
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD', '1')
import comfy.options
comfy.options.enable_args_parsing()
import logging
logging.basicConfig(level=logging.INFO)
started = time.perf_counter()
import torch, numpy as np
from PIL import Image
import folder_paths, nodes, comfy.sample, comfy.samplers, comfy.model_management
from comfy_extras.nodes_minimax_h3 import MiniMaxH3ReferenceToVideo, MiniMaxH3SigmaShift

torch.set_num_threads(6)
torch.backends.cuda.enable_cudnn_sdp(False)
for kind in ['diffusion_models', 'text_encoders', 'vae']:
    folder_paths.add_model_folder_path(kind, str(cache / kind), is_default=True)
if base_h3:folder_paths.add_model_folder_path('diffusion_models',str(base_cache/'diffusion_models'),is_default=True)
if singularity:
    folder_paths.add_model_folder_path('diffusion_models', str(singularity_cache), is_default=True)
    folder_paths.add_model_folder_path('loras', str(singularity_cache/'experimental'), is_default=True)
output = pathlib.Path(request['output'])
output.parent.mkdir(exist_ok=True, parents=True)
timings = {}
def mark(stage, since):
    torch.cuda.synchronize()
    timings[stage] = round(time.perf_counter() - since, 3)
    print(json.dumps({'stage': stage, 'seconds': timings[stage]}, ensure_ascii=False), flush=True)
    (output.with_suffix('.progress.json')).write_text(json.dumps({'timings': timings, 'stage': stage}))

with torch.inference_mode():
    tick = time.perf_counter()
    vae = nodes.VAELoader().load_vae('minimax_h3_video_vae_fp16.safetensors')[0]
    audio_vae = nodes.VAELoader().load_vae('minimax_h3_audio_vae_fp32.safetensors')[0]
    clip = nodes.CLIPLoader().load_clip('qwen3vl_32b_minimax_h3_int8_convrot.safetensors', 'minimax')[0]
    mark('conditioner_load', tick)
    images = {f'ref_image_{i}': torch.from_numpy(np.array(Image.open(p).convert('RGB')).astype(np.float32) / 255)[None]
        for i, p in enumerate(request['images'])}
    audios = {}
    audio_files=request.get('audios')or([request['audio']]if request.get('audio')else[])
    if len(audio_files)>3:raise ValueError('H3 accepts up to three audio references; use a combined dialogue reference for more turns')
    for audio_index,path in enumerate(audio_files):
        import soundfile as sf
        data,sr=sf.read(path,dtype='float32',always_2d=True)
        audios[f'ref_audio_{audio_index}']={'waveform':torch.from_numpy(data.T.copy())[None],'sample_rate':sr}
    tick = time.perf_counter()
    positive, latent = MiniMaxH3ReferenceToVideo.execute(clip=clip, vae=vae, audio_vae=audio_vae,
        prompt=request['prompt'], width=request.get('width',864), height=request.get('height',480), length=frame_count,
        ref_image_size='match', ref_images=images, ref_audios=audios)
    mark('reference_encoding', tick)
    del clip, images, audios
    comfy.model_management.unload_all_models()
    gc.collect(); torch.cuda.empty_cache()
    tick = time.perf_counter()
    model = nodes.UNETLoader().load_unet('minimax_h3_ref2va_pruned_int8_convrot.safetensors' if base_h3 else verified['file'] if singularity else 'fasth3_omniref_8step_pruned_int8_convrot.safetensors', 'default')[0]
    adapter_patch_count=0
    if singularity:
        model = nodes.LoraLoaderModelOnly().load_lora_model_only(model,'minimax_h3_dmd_ref2va_8step_turbo_pruned.safetensors',1.0)[0]
        adapter_patch_count=len(model.patches)
        assert adapter_patch_count>0, 'Turbo adapter did not match this checkpoint'
        print(json.dumps({'adapterPatchedParameters':adapter_patch_count}),flush=True)
    model = MiniMaxH3SigmaShift.execute(model, 12.0, 3.0)[0]
    # The PDD student fuses 32 heads in eight groups of four. Build its shifted
    # time grid explicitly; changing a base H3 checkpoint to 8 steps isn't equivalent.
    steps=20 if base_h3 else 8
    base = torch.linspace(.999, 0, steps+1)
    sigmas = comfy.samplers.calculate_sigmas(model.get_model_object('model_sampling'), 'simple', steps) if singularity or base_h3 else 12 * base / (1 + 11 * base)
    noise = comfy.sample.prepare_noise(latent['samples'], request['seed'])
    comfy.model_management.load_models_gpu([model])
    mark('transformer_load', tick)
    step_times = []
    tick = time.perf_counter()
    def step_done(step, x0, x, total):
        torch.cuda.synchronize()
        step_times.append(round(time.perf_counter()-tick,3))
        print(json.dumps({'step': step+1, 'total': total, 'denoiseElapsed': step_times[-1]}), flush=True)
        (output.with_suffix('.progress.json')).write_text(json.dumps({'stage':f'denoise {step+1}/{total}','timings':{**timings,f'denoise {step+1}/{total}':step_times[-1]}}))
    samples = comfy.sample.sample_custom(model, noise, 1.0, comfy.samplers.sampler_object('euler'), sigmas,
        positive, [], latent['samples'], callback=step_done, seed=request['seed'])
    mark('denoise', tick)
    del model, positive, noise
    comfy.model_management.unload_all_models(); gc.collect(); torch.cuda.empty_cache()
    tick = time.perf_counter()
    # Use the model's native causal VAE decode, including its internal segments.
    video = nodes.VAEDecode().decode(vae, {'samples': samples})[0]
    audio_latent = samples.unbind()[-1]
    audio = audio_vae.decode(audio_latent).movedim(-1,1)
    std = (audio.std(dim=[1,2], keepdim=True)*5).clamp_min(1)
    audio = audio/std
    sr = getattr(audio_vae, 'audio_sample_rate_output', getattr(audio_vae, 'audio_sample_rate',32000))
    mark('decode', tick)
    import soundfile as sf
    wav = output.with_suffix('.wav'); sf.write(wav, audio[0].float().cpu().numpy().T, sr)
    frames = (video[:frame_count].clamp(0,1)*255).round().byte().cpu().numpy()
    height,width = frames.shape[1:3]
    tick = time.perf_counter()
    encoder = subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
        '-s',f'{width}x{height}','-r','24','-i','pipe:0','-i',str(wav),'-c:v','libx264','-crf','18',
        '-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-shortest','-movflags','+faststart',str(output)],stdin=subprocess.PIPE)
    encoder.communicate(frames.tobytes())
    if encoder.returncode: raise RuntimeError('FastH3 output encoding failed')
    mark('encode', tick)
    metadata = {'model': spec, 'runtime': 'native ComfyUI', 'attention': 'native dense attention',
        'quantization': 'Base H3 pruned INT8 ConvRot, no Turbo LoRA; shared INT8 encoder' if base_h3 else 'Singularity v2 pruned INT8 + pruned 8step Turbo LoRA; shared INT8 ConvRot text encoder' if singularity else 'INT8 ConvRot diffusion + text encoder; FP16 video VAE; FP32 audio VAE',
        'timings': timings, 'totalSeconds': round(time.perf_counter()-started,3), 'stepTimes': step_times,
        'modelKey':'minimax_h3'if base_h3 else'singularity_v2'if singularity else'fasth3','adapterPatchedParameters':adapter_patch_count,'sigmaSchedule':sigmas.tolist(),'steps':steps,'frames':len(frames),'fps':24,'width':width,'height':height,'nativeAudio':True,
        'peakAllocatedGB':round(torch.cuda.max_memory_allocated()/1024**3,3),
        'images':[{ 'file':pathlib.Path(p).name,'sha256':hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()} for p in request['images']],
        'audioReference':pathlib.Path(request['audio']).name if request.get('audio') else None,'audioReferences':[{'file':pathlib.Path(path).name,'sha256':hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()}for path in audio_files],'dialogueReferenceMode':request.get('dialogueReferenceMode','combined'),
        'seed':request['seed'], 'prompt':request['prompt'], 'cudaDevice':torch.cuda.get_device_name(0),
        'torch':torch.__version__, 'note':'Native Comfy single-resolution 8-step trial. Singularity uses the Deno adapter and schedule; the optional 7+1 latent upscale pass is not applied.'}
    pathlib.Path(str(output)+'.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2))
    print(json.dumps(metadata,ensure_ascii=False),flush=True)
