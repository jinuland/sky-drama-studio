"""Mix a separate, speech-free sound track without replacing dialogue."""
import pathlib,subprocess

def normalize_sound(source,destination):
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-vn','-t','120','-ar','48000','-ac','2','-c:a','pcm_s16le',str(destination)],check=True,capture_output=True,timeout=60)

def mix_filter(scene,duration):
    gain=float(scene.get('soundGainDb',-18));start=float(scene.get('soundStart',0))
    if not -60<=gain<=6 or not 0<=start<duration:raise ValueError('환경음·효과음 볼륨과 시작 시간을 확인해 주세요.')
    return f'[0:a]apad,atrim=duration={duration},asetpts=PTS-STARTPTS[dialogue];[1:a]asetpts=PTS-STARTPTS,volume={gain}dB,adelay={round(start*1000)}:all=1,apad,atrim=duration={duration}[sound];[dialogue][sound]amix=inputs=2:duration=first:normalize=0,apad=pad_dur=0.005,alimiter=limit=0.95:level=false:attack=5,atrim=start=0.005:duration={duration},asetpts=PTS-STARTPTS[mixed]'

def local_sound(folder,name):
    file=pathlib.Path(folder)/name
    if file.parent.resolve()!=pathlib.Path(folder).resolve()or not file.is_file():raise ValueError('환경음·효과음 파일을 찾을 수 없습니다.')
    return file
