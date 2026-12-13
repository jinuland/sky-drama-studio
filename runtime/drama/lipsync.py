"""Audio-conditioned mouth editing followed by an independent face recheck."""
import json, os, pathlib, subprocess, uuid
from PIL import Image, ImageOps, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIPSYNC = {'repo': 'ByteDance/LatentSync-1.6', 'revision': 'c42c7e6c8e9c213626389fa7d9a3c444b8536353', 'codeRevision': 'a229c3948406bc2cf6eaf4873e662e70c6a04746', 'license': 'OpenRAIL++ (weights), Apache-2.0 (code)'}

def dub_video(scene, folder, progress):
    if not scene.get('voiceAudio'): raise ValueError('배우 대사 음성을 먼저 생성해 주세요.')
    name = f'{scene["id"]}-dub-{uuid.uuid4().hex[:8]}.mp4'
    request = {'video': str(folder / scene['video']), 'audio': str(folder / scene['voiceAudio']), 'output': str(folder / name), 'temporary': str(folder / ('lipsync-temp-' + uuid.uuid4().hex[:8])), 'seed': scene['seed']}
    task = folder / name.replace('.mp4', '-task.json'); task.write_text(json.dumps(request))
    env = {**os.environ, 'HF_HOME': str(ROOT / 'data/models')}; env.pop('PYTORCH_ALLOC_CONF', None); env.pop('PYTORCH_CUDA_ALLOC_CONF', None)
    executable = ROOT / 'lipsync-env/bin/python'
    if not executable.exists(): raise ValueError('입 모양 모델 실행 환경을 준비하고 있습니다.')
    with (folder / name.replace('.mp4', '.log')).open('w') as log:
        subprocess.run([str(executable), str(pathlib.Path(__file__).with_name('lipsync_worker.py')), str(task)], cwd=ROOT / 'vendors/LatentSync', env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1200)
    return name, {'model': LIPSYNC, 'inputVideo': scene['video'], 'inputAudio': scene['voiceAudio'], 'voiceVersion': scene['voiceMeta']['voiceVersion'], 'steps': 20, 'guidanceScale': 1.5, 'seed': scene['seed'], 'videoFps':25, 'audioSampleRate':48000, 'inputFrameRateNormalization':'25fps with timestamp resampling','selectionManifest':name+'.selection.json'}

def check_lipsync_target(video_name, references, checker, folder):
    name=video_name+'.selection.json'
    selection=json.loads((folder/name).read_text())
    files=selection['faces']
    if not files:raise ValueError('입 모양 모델의 실제 대상 얼굴을 확인하지 못했습니다.')
    result=checker.check_sequence(references,(Image.open(folder/f).convert('RGB')for f in files))
    result.update(method='FaceNet verification of actual LatentSync affine targets',selectionManifest=name)
    return result,[name,*files]

def check_dub(video, references, checker, folder, require_audio=True):
    meta = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(video)], text=True))
    audio_present=any(s['codec_type'] == 'audio' for s in meta['streams'])
    if require_audio and not audio_present: raise ValueError('입 모양 결과에 음성 트랙이 없습니다.')
    duration = float(meta['format']['duration']); tiles = []; samples = []
    video_stream=next(s for s in meta['streams']if s['codec_type']=='video')
    tile_size=(252,448)if video_stream['height']>video_stream['width']else(448,252)
    for label, timepoint in [('start', 0.12), ('middle', duration/2), ('end', max(0.12, duration-0.2))]:
        file = folder / (video.stem + '-' + label + '.png')
        subprocess.run(['ffmpeg', '-y', '-ss', str(timepoint), '-i', str(video), '-frames:v', '1', str(file)], check=True, capture_output=True, timeout=30)
        frame = Image.open(file).convert('RGB'); samples.append({'position': label, 'seconds': round(timepoint, 3), **checker.check(references, frame)})
        tile = ImageOps.pad(frame, tile_size, color=(15,15,18)); ImageDraw.Draw(tile).text((10, 10), label.upper(), fill='white', stroke_width=2, stroke_fill='black'); tiles.append(tile)
    sheet = Image.new('RGB', (tile_size[0]*3, tile_size[1]))
    for i, tile in enumerate(tiles): sheet.paste(tile, (i*tile_size[0], 0))
    name = video.stem + '-check.jpg'; sheet.save(folder / name, quality=94)
    sequence = checker.check_video(references, video)
    stream=next(s for s in meta['streams']if s['codec_type']=='video')
    return {'status': 'matched' if all(s['status'] == 'matched' for s in samples) and sequence['status']=='matched' else 'review', 'samples': samples, 'sequence':sequence, 'contactSheet': name, 'duration': duration, 'width':stream['width'], 'height':stream['height'], 'audioPresent': audio_present, 'note': '전체 디코딩 프레임에서 배우 얼굴을 검사했고 대표 3장을 표시합니다. 음소 동기화의 정확도는 별도 검토가 필요합니다.'}
