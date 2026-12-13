"""H3/FastH3 source length uses the native 17k+5 grid; edit time is separate."""
import math
FPS=24
MAX_SECONDS=15

def generation_seconds(scene):
    value=float(scene.get('generationDuration',max(5,float(scene.get('editDuration',scene.get('duration',5.04))))))
    if not math.isfinite(value) or not 4<=value<=MAX_SECONDS:
        raise ValueError('H3/FastH3 생성 길이는 4~15초로 지정해 주세요.')
    return value

def frame_count(seconds):
    seconds=float(seconds)
    if not math.isfinite(seconds) or not 4<=seconds<=MAX_SECONDS:
        raise ValueError('H3/FastH3 생성 길이는 4~15초 범위입니다.')
    return 5+17*math.ceil((seconds*FPS-5)/17)

def scene_frames(scene):return frame_count(generation_seconds(scene))
