"""Verify the assembled MP4, including its actual re-encoded dialogue track."""
import json
import subprocess
import time
from .audio_pipeline import measure_recordings
from .voice_quality import voice_quality_check

def verify(project, folder, progress):
    name=project['export']['video'];path=folder/name
    progress(.05,'완성 MP4 전체 프레임과 오디오를 디코딩합니다.')
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(path)],text=True))
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True,capture_output=True,timeout=120)
    actor=next(a for a in project['actors'] if a.get('voiceReference'))
    cases=[];offset=0
    for i,scene in enumerate(project['scenes']):
        duration=scene.get('dubCheck',{}).get('duration',scene['duration'])
        audio='study-final-'+scene['id']+'.wav'
        subprocess.run(['ffmpeg','-v','error','-y','-ss',str(offset),'-i',str(path),'-t',str(duration),'-vn','-ar','16000','-ac','1',str(folder/audio)],check=True,capture_output=True,timeout=60)
        cases.append({'actorId':actor['id'],'audio':audio,'text':scene['dialogue'],'sceneId':scene['id']});offset+=duration
    audio='study-final-full.wav'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(path),'-vn','-ar','16000','-ac','1',str(folder/audio)],check=True,capture_output=True,timeout=60)
    cases.append({'actorId':actor['id'],'audio':audio,'text':' '.join(s['dialogue'] for s in project['scenes']),'sceneId':'full'})
    progress(.5,'연결한 MP4의 실제 대사와 목소리를 다시 검사합니다.')
    metrics=measure_recordings(project,folder,cases,'study-final')
    for row in metrics['cases']:row['qualityCheck']=voice_quality_check(row)
    video=next(s for s in probe['streams'] if s['codec_type']=='video')
    report={'video':name,'report':'study-final-verification.json','createdAt':time.time(),'audioVideoDecode':True,
            'framesDecoded':int(video['nb_read_frames']),'width':video['width'],'height':video['height'],'fps':video['avg_frame_rate'],
            'duration':float(probe['format']['duration']),'streams':probe['streams'],'metrics':metrics,
            'passed':all(r['qualityCheck']['status']=='matched' for r in metrics['cases']),
            'note':'Checks the assembled MP4 audio, including each cut and the whole movie. ASR and speaker embeddings do not measure acting, perceived naturalness or phoneme-level lip sync.'}
    (folder/report['report']).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report
