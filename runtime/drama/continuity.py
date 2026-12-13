"""Capture immutable last-frame references; detect changed upstream shots."""
import hashlib, pathlib, subprocess, time, uuid
from PIL import Image

def source_video(scene):
    return scene.get('dubbedVideo') or scene.get('video')

def stale_continuity(project, scene, seen=None):
    link = scene.get('continuity')
    if not link: return False
    seen = set(seen or ())
    if scene['id'] in seen: return True
    seen.add(scene['id'])
    index = next((i for i,s in enumerate(project['scenes']) if s['id']==scene['id']), -1)
    if index <= 0 or project['scenes'][index-1]['id'] != link['sourceSceneId']: return True
    source = project['scenes'][index-1]
    return (not source or source_video(source) != link['sourceVideo']
            or project['castVersion'] != link['castVersion']
            or stale_continuity(project, source, seen))

def capture_last_frame(project, source, folder):
    name = source_video(source)
    if not name: raise ValueError('이어갈 장면의 영상을 먼저 만들어 주세요.')
    if stale_continuity(project, source): raise ValueError('앞 장면의 연결 기준이 바뀌었습니다. 앞 장면부터 다시 연결해 주세요.')
    folder = pathlib.Path(folder)
    if pathlib.Path(name).name != name or not (folder/name).is_file():
        raise ValueError('이어갈 원본 영상 파일을 찾을 수 없습니다.')
    target = 'continuation-' + uuid.uuid4().hex[:12] + '.png'
    try:
        # Decode through EOF: seeking near the duration can miss a final B-frame.
        subprocess.run(['ffmpeg','-v','error','-y','-i',str(folder/name),'-an',
                        '-vf','reverse','-frames:v','1',str(folder/target)],
                       check=True, capture_output=True, timeout=60)
        with Image.open(folder/target) as image: image.verify()
    except (subprocess.SubprocessError, OSError) as exc:
        (folder/target).unlink(missing_ok=True)
        raise ValueError('마지막 프레임을 추출하지 못했습니다. 원본 영상을 확인해 주세요.') from exc
    link = {'sourceSceneId':source['id'],'sourceVideo':name,
            'sourceVideoSHA256':hashlib.sha256((folder/name).read_bytes()).hexdigest(),
            'castVersion':project['castVersion'],'capturedAt':time.time()}
    return target, link

def apply_last_frame(project, scene, source, folder):
    from .store import invalidate_scene
    image, link = capture_last_frame(project, source, folder)
    invalidate_scene(scene)
    scene.update(image=image,continuity=link,castVersion=project['castVersion'],status='image_ready',
        imageCheck={'status':'review','actors':[], 'note':'이전 영상의 마지막 프레임입니다. 배우 외형을 직접 확인해 주세요.'},
        imageMeta={'source':'previous_video_last_frame','continuity':link})
    project.pop('export',None)
    return image
