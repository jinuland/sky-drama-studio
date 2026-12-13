"""Pinned LatentSync 1.6 inference, isolated from modern Diffusers/Transformers."""
import json, pathlib, shutil, subprocess, sys
import torch
import numpy as np
from PIL import Image
from omegaconf import OmegaConf
from diffusers import AutoencoderKL, DDIMScheduler
from accelerate.utils import set_seed
from huggingface_hub import snapshot_download

ROOT = pathlib.Path(__file__).resolve().parents[2]
VENDOR = ROOT / 'vendors/LatentSync'
sys.path.insert(0, str(VENDOR))
from latentsync.models.unet import UNet3DConditionModel
from latentsync.pipelines.lipsync_pipeline import LipsyncPipeline
from latentsync.whisper.audio2feature import Audio2Feature

request = json.loads(pathlib.Path(sys.argv[1]).read_text())
from gpu_lease import acquire
_gpu_lease=acquire()
torch.set_num_threads(6)
temporary=pathlib.Path(request['temporary']);temporary.mkdir(parents=True,exist_ok=True)
normalized=temporary/'source-25fps.mkv'
# The released model uses 25fps. Preserve the source duration when resampling,
# so the pipeline never loops the start frames to fill a 24→25fps mismatch.
subprocess.run(['ffmpeg','-y','-i',request['video'],'-vf','fps=25','-an','-c:v','ffv1',str(normalized)],check=True,capture_output=True,timeout=90)
config = OmegaConf.load(VENDOR / 'configs/unet/stage2_512.yaml')
scheduler = DDIMScheduler.from_pretrained(str(VENDOR / 'configs'))
audio_encoder = Audio2Feature(model_path=str(VENDOR / 'checkpoints/whisper/tiny.pt'), device='cuda', num_frames=config.data.num_frames, audio_feat_length=config.data.audio_feat_length)
vae_dir = snapshot_download('stabilityai/sd-vae-ft-mse', revision='31f26fdeee1355a5c34592e401dd41e45d25a493', local_files_only=True)
vae = AutoencoderKL.from_pretrained(vae_dir, torch_dtype=torch.float16, local_files_only=True)
vae.config.scaling_factor = 0.18215; vae.config.shift_factor = 0
unet, _ = UNet3DConditionModel.from_pretrained(OmegaConf.to_container(config.model), str(VENDOR / 'checkpoints/latentsync_unet.pt'), device='cpu')
unet = unet.to(dtype=torch.float16)
pipeline = LipsyncPipeline(vae=vae, audio_encoder=audio_encoder, unet=unet, scheduler=scheduler).to('cuda')
set_seed(request['seed'])
processed=temporary/'lip-output.mp4'
# Record the actual source faces selected by the pinned largest-face detector.
# A creature may trigger the separate human-face review detector; verify that
# the mouth model really targeted the human reference after inference.
selection=[]
original_affine=pipeline.affine_transform_video
def record_affine(video_frames):
    faces,boxes,matrices=original_affine(video_frames)
    for face in faces:
        pixels=face.detach().cpu().permute(1,2,0).numpy().astype(np.uint8)
        image=Image.fromarray(pixels)
        w,h=image.size;image=image.crop((int(w*.1),int(h*.1),int(w*.9),int(h*.9)))
        image.thumbnail((256,256))
        name=pathlib.Path(request['output']).stem+f'-target-{len(selection):04d}.png'
        image.save(pathlib.Path(request['output']).parent/name)
        selection.append(name)
    pathlib.Path(request['output']+'.selection.json').write_text(json.dumps({'method':'pinned LatentSync largest-face affine target; central 80 percent','faces':selection}))
    return faces,boxes,matrices
pipeline.affine_transform_video=record_affine
pipeline(video_path=str(normalized), audio_path=request['audio'], video_out_path=str(processed), num_frames=config.data.num_frames, num_inference_steps=20, guidance_scale=1.5, weight_dtype=torch.float16, width=512, height=512, mask_image_path=config.data.mask_image_path, temp_dir=str(temporary/'pipeline'))
# Internal Whisper features use 16kHz; deliver the original aligned voice
# instead of that analysis waveform. This leaves generated video pixels intact.
subprocess.run(['ffmpeg','-y','-i',str(processed),'-i',request['audio'],'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-ar','48000','-shortest','-movflags','+faststart',request['output']],check=True,capture_output=True,timeout=90)
shutil.rmtree(temporary)
