"""Pinned AI video SR. Preserve source frames, frame rate and compressed speech."""
import hashlib, json, math, os, pathlib, subprocess, sys, time
from fractions import Fraction
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD','1')
import torch
from diffusers import Kandinsky6SRPipeline
from diffusers.utils import load_video, export_to_video
from huggingface_hub import snapshot_download

request=json.loads(pathlib.Path(sys.argv[1]).read_text());started=time.time()
spec=json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())['upscale']
torch.set_num_threads(6);torch.backends.cuda.enable_cudnn_sdp(False)
snapshot=snapshot_download(spec['repo'],revision=spec['revision'],cache_dir='/opt/dlami/nvme/scene-models',
                           ignore_patterns=['*.md','*.png','*.jpg'],max_workers=4)
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',request['input']],text=True))
stream=next(s for s in probe['streams']if s['codec_type']=='video');fps=float(Fraction(stream['avg_frame_rate']))
frames=load_video(request['input']);original_frames=len(frames)
if not frames:raise ValueError('Source video has no frames')
# The KVAE needs 1+4k frames. Pad at the end, then REMOVE those padding frames.
padded=1+math.ceil((original_frames-1)/4)*4
frames.extend([frames[-1]]*(padded-original_frames))
# Torch 2.10 max-autotune synthesizes randn() inputs for integer flex-attention
# masks on new clip shapes, which fails with normal_kernel_cuda(Int). Keep the
# standard compiled kernel selection; model weights and SR steps are unchanged.
torch._inductor.config.max_autotune=False
pipe=Kandinsky6SRPipeline.from_pretrained(snapshot,torch_dtype=torch.bfloat16,local_files_only=True)
pipe.enable_model_cpu_offload()
pipe.transformer.set_attention_backend('flex')
pipe.transformer.compile_repeated_blocks(fullgraph=True)
print('AI video SR: source frames',original_frames,'scale',request['scale'],flush=True)
result=pipe(video=frames,resolution_scale=request['scale'],num_inference_steps=2,
            generator=torch.Generator('cuda').manual_seed(request['seed'])).frames[0][:original_frames]
temporary=pathlib.Path(request['output']).with_suffix('.silent.mp4')
export_to_video(result,str(temporary),fps=fps,quality=8)
subprocess.run(['ffmpeg','-y','-i',str(temporary),'-i',request['input'],'-map','0:v:0','-map','1:a:0?',
                '-c','copy','-movflags','+faststart',request['output']],check=True,capture_output=True,timeout=90)
temporary.unlink()
actual=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',request['output']],text=True))
video=next(s for s in actual['streams']if s['codec_type']=='video')
audio_present=any(s['codec_type']=='audio'for s in probe['streams'])
audio_hashes={};decoded_audio_hashes={}
source_av_offset=output_av_offset=None
if audio_present:
    for key,path in [('source',request['input']),('output',request['output'])]:
        audio_hashes[key]=subprocess.check_output(['ffmpeg','-v','error','-i',path,'-map','0:a:0','-c:a','copy','-f','hash','-hash','sha256','-'],text=True).strip()
        decoded_audio_hashes[key]=subprocess.check_output(['ffmpeg','-v','error','-i',path,'-map','0:a:0','-c:a','pcm_s16le','-f','hash','-hash','sha256','-'],text=True).strip()
    if audio_hashes['source']!=audio_hashes['output']:raise ValueError('SR audio packet hash differs from source')
    if decoded_audio_hashes['source']!=decoded_audio_hashes['output']:raise ValueError('SR decoded audio hash differs from source')
    source_audio=next(s for s in probe['streams']if s['codec_type']=='audio')
    output_audio=next(s for s in actual['streams']if s['codec_type']=='audio')
    source_av_offset=float(source_audio.get('start_time',0))-float(stream.get('start_time',0))
    output_av_offset=float(output_audio.get('start_time',0))-float(video.get('start_time',0))
    if abs(source_av_offset-output_av_offset)>1/float(source_audio['sample_rate']):raise ValueError('SR changed the audio/video start offset')
if abs(float(Fraction(video['avg_frame_rate']))-fps)>1e-6:raise ValueError('SR changed source frame rate')
meta={'model':spec,'inputVideo':pathlib.Path(request['input']).name,'inputSHA256':hashlib.sha256(pathlib.Path(request['input']).read_bytes()).hexdigest(),
      'sourceWidth':stream['width'],'sourceHeight':stream['height'],'width':video['width'],'height':video['height'],
      'frames':int(video['nb_frames']),'fps':fps,'duration':float(actual['format']['duration']),'scale':request['scale'],
      'stepsPerTile':2,'seed':request['seed'],'seconds':round(time.time()-started,2),'sourceFrames':original_frames,
      'temporaryPaddingFrames':padded-original_frames,'sourceAudioStreamCopied':audio_present,
      'audioPacketHashes':audio_hashes,'audioPacketsVerified':bool(audio_present and audio_hashes['source']==audio_hashes['output']),
      'decodedAudioHashes':decoded_audio_hashes,'decodedAudioVerified':bool(audio_present and decoded_audio_hashes['source']==decoded_audio_hashes['output']),
      'sourceAVStartOffset':source_av_offset,'outputAVStartOffset':output_av_offset,'frameRateVerified':True,
      'note':'AI 초해상도 출력입니다. 원본은 별도 보관하며 결과 픽셀 크기를 기록합니다. 얼굴 검사는 후속 작업입니다.'}
if meta['frames']!=original_frames:raise ValueError('SR changed source frame count')
pathlib.Path(request['output']+'.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2));print(json.dumps(meta),flush=True)
