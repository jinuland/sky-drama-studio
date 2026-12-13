"""Normalize audio/video streams, preserve originals, and assemble exact editorial cuts."""
import json,pathlib,subprocess,uuid

def probe(file):return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(file)],text=True))
def tc(seconds):
 ms=round(seconds*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
def ass_time(seconds):
 cs=round(seconds*100);return f'{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}'
def ass_text(text):return str(text).replace('\\','＼').replace('{','｛').replace('}','｝').replace('\n','\\N')
def assemble(project,folder,silent,progress):
 folder=pathlib.Path(folder);run=uuid.uuid4().hex[:8];cuts=folder/('assembly-'+run);cuts.mkdir()
 vertical=project.get('aspectRatio')=='9:16';width,height=(720,1280)if vertical else(864,480);offset=0.;cues=[];rows=[];safety_files=[]
 for i,s in enumerate(project['scenes']):
  if not silent:
   from .non_dialogue import ensure_speech_free
   safety_files.extend(ensure_speech_free(s,folder))
  name=s.get('video')if silent else s.get('dubbedVideo')or(s.get('video')if not s.get('dialogue')else None)
  if not name:raise ValueError('음성 또는 영상이 누락된 장면입니다: '+s['id'])
  src=folder/name;info=probe(src);available=float(info['format']['duration']);duration=min(float(s.get('editDuration',available)),available)
  duration=round(duration*24)/24
  if duration<=0:raise ValueError('편집 길이를 확인해 주세요.')
  native=s.get('videoMeta',{}).get('nativeDialogueTiming',{})
  native_timed=native.get('status')=='aligned'and native.get('sourceVideo')==name
  turns=native['turns']if native_timed else s.get('voiceMeta',{}).get('turns',[])
  speech=s.get('voiceMeta',{}).get('duration')
  if not native_timed and s.get('dialogue') and speech and min(float(speech)/max(1,s.get('voiceMeta',{}).get('tempoRatio',1)),available)>duration+.05:raise ValueError('편집으로 대사가 잘리는 장면입니다: '+s['id'])
  if turns and max(t['start']+t['duration']for t in turns)>duration+.05:raise ValueError('편집으로 대사가 잘리는 장면입니다: '+s['id'])
  output=cuts/(str(i)+'.mkv');has_audio=not silent and any(x['codec_type']=='audio'for x in info['streams'])
  cmd=['ffmpeg','-v','error','-y','-i',str(src)]
  if not has_audio:cmd+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
  cmd+=['-map','0:v:0','-map','0:a:0'if has_audio else'1:a:0','-t',str(duration),'-vf',f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,setpts=PTS-STARTPTS','-af',f'apad,atrim=duration={duration},asetpts=PTS-STARTPTS','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','pcm_s16le','-ar','48000','-ac','2',str(output)]
  subprocess.run(cmd,check=True,capture_output=True,timeout=120)
  if s.get('soundTrack')and not silent:
   from .soundtrack import local_sound,mix_filter
   mixed=cuts/(str(i)+'-sound.mkv')
   subprocess.run(['ffmpeg','-v','error','-y','-i',str(output),'-i',str(local_sound(folder,s['soundTrack'])),'-filter_complex',mix_filter(s,duration),'-map','0:v:0','-map','[mixed]','-c:v','copy','-c:a','pcm_s16le','-ar','48000','-ac','2','-t',str(duration),str(mixed)],check=True,capture_output=True,timeout=120)
   output=mixed
  actual=float(probe(output)['format']['duration'])
  if abs(actual-duration)>.1:raise ValueError('편집 영상 길이를 확인해 주세요.')
  if turns:
   for turn in turns:cues.append((offset+turn['start'],offset+turn['start']+turn['duration'],turn['text']))
  elif s.get('dialogue'):cues.append((offset,offset+duration,('무전 · 'if s.get('voiceover')else'')+s['dialogue']))
  rows.append({'sceneId':s['id'],'source':name,'cut':str(output.relative_to(folder)),'start':round(offset,3),'duration':round(duration,3),'addedSilentAudio':not has_audio,'soundTrack':s.get('soundTrack')if not silent else None,'soundGainDb':s.get('soundGainDb',-18),'soundStart':s.get('soundStart',0)});offset+=duration
  progress(.1+.65*(i+1)/len(project['scenes']),'장면별 길이·화면·음성 트랙을 정리합니다.')
 subtitle=folder/f'subtitles-{run}.srt';subtitle.write_text('\n'.join(f'{i+1}\n{tc(a)} --> {tc(b)}\n{line}\n'for i,(a,b,line)in enumerate(cues)))
 ass=folder/f'subtitles-{run}.ass'
 header=f'''[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Noto Sans CJK KR,40,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,24,24,74,1
Style: Notice,Noto Sans CJK KR,20,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1,1,7,20,20,25,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
'''
 events=[f'Dialogue: 0,{ass_time(a)},{ass_time(b)},Default,,0,0,0,,{ass_text(line)}'for a,b,line in cues]
 if project.get('fictionNotice'):events.append(f'Dialogue: 1,0:00:00.00,{ass_time(offset)},Notice,,0,0,0,,{ass_text(project["fictionNotice"])}')
 if project.get('endingCard'):events.append(f'Dialogue: 1,{ass_time(max(0,offset-2))},{ass_time(offset)},Default,,0,0,180,,{ass_text(project["endingCard"])}')
 ass.write_text(header+'\n'.join(events)+'\n')
 manifest=cuts/'concat.txt';manifest.write_text('\n'.join(f"file '{pathlib.Path(row['cut']).name}'"for row in rows))
 output=folder/f'drama-{run}.mp4';escaped=str(ass).replace('\\','\\\\').replace(':','\\:').replace("'","'\\''")
 cmd=['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(manifest)]
 if project.get('burnCaptions',True):cmd+=['-vf',f"ass=filename='{escaped}'",'-c:v','libx264','-preset','fast','-crf','18']
 else:cmd+=['-c:v','copy']
 cmd+=['-c:a','aac','-b:a','160k','-movflags','+faststart',str(output)]
 progress(.85,'자막을 넣고 한 편으로 연결합니다.');subprocess.run(cmd,check=True,capture_output=True,timeout=240)
 result=probe(output);length=float(result['format']['duration'])
 if abs(length-offset)>.2:raise ValueError('최종 영상 길이가 편집표와 다릅니다.')
 subprocess.run(['ffmpeg','-v','error','-i',str(output),'-f','null','-'],check=True,capture_output=True,timeout=120)
 meta={'video':output.name,'subtitles':subtitle.name,'captionSource':ass.name,'duration':round(length,3),'width':width,'height':height,'cuts':rows,'assemblyResizeOnly':True,'audioTimeline':'continuous PCM intermediates; single final AAC encode','perCutAACPaddingRemoved':True,'burnedCaptions':project.get('burnCaptions',True),'decodedThroughEOF':True,'safetyFiles':safety_files,'note':'원본 생성 파일은 보존했습니다. 최종 편집본의 연기·음성·연결은 별도 검토가 필요합니다.'}
 return meta
