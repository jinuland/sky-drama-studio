"""Keep native A/V as evidence, exclude its unrequested voices from silent cuts."""
import hashlib,json,pathlib,subprocess,uuid,wave

PROFILES=('silence','rain','rain_train')

def ensure_speech_free(scene,folder):
    """Only joint A/V cuts with explicitly empty dialogue use this policy.

    The native soundtrack is never mixed into the selected version. This is a
    source-selection guarantee, not an ASR claim or an edit of talking mouths.
    """
    if str(scene.get('dialogue') or '').strip() or not scene.get('videoMeta',{}).get('nativeAudio'):
        return []
    folder=pathlib.Path(folder);source=folder/scene['video']
    if source.resolve().parent!=folder.resolve():raise ValueError('잘못된 영상 경로입니다.')
    profile=scene.get('noDialogueSoundProfile','silence')
    if profile not in PROFILES:raise ValueError('무대사 컷 환경음 설정을 확인해 주세요.')
    digest=hashlib.sha256(source.read_bytes()).hexdigest();old=scene.get('dubMeta',{})
    if (old.get('audioMode')=='speech_free_ambience' and old.get('sourceSHA256')==digest
        and old.get('soundProfile')==profile and (folder/scene.get('dubbedVideo','')).is_file()):return []
    if scene.get('dubbedVideo'):
        scene.setdefault('videoHistory',[]).append({k:scene[k]for k in ('dubbedVideo','dubMeta','dubCheck')if k in scene})
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-of','json',str(source)],text=True));duration=float(info['format']['duration'])
    stamp=uuid.uuid4().hex[:8];audio=f'{scene["id"]}-environment-{stamp}.wav';output=f'{scene["id"]}-no-dialogue-{stamp}.mp4'
    rate=48000;count=round(duration*rate)
    import numpy as np
    from scipy.signal import lfilter
    rng=np.random.default_rng(int(digest[:8],16));samples=np.zeros((count,2),dtype=np.float64)
    if profile!='silence':
        for channel in range(2):
            noise=rng.standard_normal(count);soft=lfilter([.18],[1,-.82],noise)
            samples[:,channel]=(.012*noise+.04*soft)
        if profile=='rain_train':
            t=np.arange(count)/rate;envelope=np.linspace(1,.15,count)
            rumble=(.008*np.sin(2*np.pi*53*t)+.005*np.sin(2*np.pi*97*t))*envelope
            samples+=rumble[:,None]
        fade=np.minimum(1,np.minimum(np.arange(count),np.arange(count)[::-1])/480)
        samples*=fade[:,None]
    with wave.open(str(folder/audio),'wb')as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(rate);f.writeframes((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())
    # Explicit mapping excludes EVERY stream of the original audio. No ASR
    # threshold or a model's promise of silence can bypass this selection.
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-i',str(folder/audio),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','160k','-t',str(duration),'-movflags','+faststart',str(folder/output)],check=True,capture_output=True,timeout=90)
    meta={'audioMode':'speech_free_ambience','nativeAudio':False,'postGenerationAudioReplacement':True,
        'replacementScope':'no_dialogue_only','sourceVideo':source.name,'sourceSHA256':digest,
        'sourceNativeAudioIncluded':False,'soundProfile':profile,'environmentAudio':audio,
        'environmentSHA256':hashlib.sha256((folder/audio).read_bytes()).hexdigest(),
        'soundSource':'procedural noise/tones; no speech model, recording or native audio',
        'videoStreamUnchanged':True,'lipSyncStatus':'not_applicable_no_dialogue',
        'note':'무대사 컷의 임의 발화를 제외했습니다. 말하는 입 모양·추가 인물은 별도 영상 검토가 필요합니다.'}
    (folder/(output+'.json')).write_text(json.dumps(meta,ensure_ascii=False,indent=2))
    scene.update(dubbedVideo=output,dubMeta=meta,dubCheck={**scene.get('videoCheck',{}),'sourceVideo':output,'videoStreamUnchanged':True})
    for field in ('dubVoiceAudio','dubVoiceCheck'):scene.pop(field,None)
    return [output,output+'.json',audio]
