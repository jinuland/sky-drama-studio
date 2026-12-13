"""Pinned H3 Ref2VA trial: actor + scene + cloned speech references, real A/V output."""
import hashlib, json, os, pathlib, subprocess, sys, time
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD', '1')
import torch
from diffusers import ModularPipeline, MiniMaxH3Transformer3DModel, TorchAoConfig
from diffusers.hooks import apply_group_offloading
from diffusers.modular_pipelines.minimax_h3 import MiniMaxH3ImageReference, MiniMaxH3AudioReference
from diffusers.utils.export_utils import encode_video
from transformers import Qwen3VLForConditionalGeneration, TorchAoConfig as TransformersTorchAoConfig
from torchao.quantization import Int8WeightOnlyConfig

request = json.loads(pathlib.Path(sys.argv[1]).read_text())
from gpu_lease import acquire
_gpu_lease=acquire()
model = json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())['minimax_h3']
snapshot = pathlib.Path('/opt/dlami/nvme/scene-models') / ('models--' + model['repo'].replace('/', '--')) / 'snapshots' / model['revision']
if not snapshot.is_dir(): raise FileNotFoundError('Pinned H3 weights are not cached')
started = time.time(); torch.set_num_threads(6)
torch.backends.cuda.enable_cudnn_sdp(False)
reference_audio=None
if request.get('audio'):
    # This pinned audio VAE expects 32kHz. Convert explicitly with FFmpeg and
    # keep the original 48kHz cloned speech, avoiding an optional torchaudio ABI.
    reference_audio=pathlib.Path(request['output']).with_suffix('.reference32k.wav')
    subprocess.run(['ffmpeg','-v','error','-y','-i',request['audio'],'-ar','32000','-ac','1','-c:a','pcm_s16le',str(reference_audio)],check=True,capture_output=True,timeout=60)
pipe = ModularPipeline.from_pretrained(snapshot, workflow='ref2va', local_files_only=True)
print('Loading INT8 reference transformer', flush=True)
pipe.update_components(transformer_ref=MiniMaxH3Transformer3DModel.from_pretrained(
    snapshot, subfolder='transformer_ref', torch_dtype=torch.bfloat16, local_files_only=True,
    quantization_config=TorchAoConfig(Int8WeightOnlyConfig(version=2), modules_to_not_convert=[
        'proj_in','audio_proj_in','context_embedder','time_embedder','time_proj','token_refiner','norm_out','proj_out','audio_proj_out']),
    low_cpu_mem_usage=True,
))
print('Loading INT8 visual-language conditioner', flush=True)
pipe.update_components(text_encoder=Qwen3VLForConditionalGeneration.from_pretrained(
    snapshot, subfolder='text_encoder', torch_dtype=torch.bfloat16, local_files_only=True,
    quantization_config=TransformersTorchAoConfig(Int8WeightOnlyConfig(version=2), modules_to_not_convert=[
        'model.visual','model.language_model.embed_tokens','model.language_model.norm','lm_head']),
))
pipe.load_components(pretrained_model_name_or_path=str(snapshot), dtype=torch.bfloat16, local_files_only=True)
pipe.transformer_ref.requires_grad_(False); pipe.text_encoder.requires_grad_(False)
offload = dict(onload_device=torch.device('cuda'), offload_device=torch.device('cpu'), use_stream=False)
pipe.transformer_ref.enable_group_offload(offload_type='block_level', num_blocks_per_group=1, **offload)
apply_group_offloading(pipe.text_encoder.model, offload_type='leaf_level', **offload)
pipe.vae.to('cuda'); pipe.audio_vae.to('cuda')
if hasattr(pipe.vae, 'enable_tiling'): pipe.vae.enable_tiling()
image_paths=request.get('images')or[request['portrait'],(request.get('image')or request['images'][-1])]
references = [MiniMaxH3ImageReference.from_file(path)for path in image_paths]
if reference_audio: references.append(MiniMaxH3AudioReference.from_file(str(reference_audio)))
print('Generating referenced video and audio', flush=True)
result = pipe(prompt=request['prompt'], references=references, width=request.get('width',1344), height=request.get('height',768),
              num_frames=request.get('frames',124), num_inference_steps=request.get('steps',31), generator=torch.Generator().manual_seed(request['seed']),
              output=['videos','audio','sampling_rate'])
encode_video(result['videos'][0], fps=24, output_path=request['output'], audio=result['audio'][0], audio_sample_rate=result['sampling_rate'])
report = {'model':model, 'quantization':'TorchAO INT8 weight only v2, BF16 compute', 'seconds':round(time.time()-started,2),
          'portrait':pathlib.Path(request['portrait']).name if request.get('portrait')else None, 'image':pathlib.Path((request.get('image')or request['images'][-1])).name,
          'images':[pathlib.Path(path).name for path in image_paths],
          'audio':reference_audio.name if reference_audio else None,'sourceAudio':pathlib.Path(request['audio']).name if request.get('audio')else None,
          'audioReferenceSampleRate':32000 if reference_audio else None,
          'audioReferenceSHA256':hashlib.sha256(reference_audio.read_bytes()).hexdigest()if reference_audio else None,'prompt':request['prompt'],
          'frames':int(result['videos'][0].shape[0]),'fps':24,'seed':request['seed'], 'width':request.get('width',1344), 'height':request.get('height',768), 'steps':request.get('steps',31)}
pathlib.Path(request['output']+'.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False), flush=True)
