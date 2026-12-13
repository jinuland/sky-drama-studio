import json,subprocess,tempfile,unittest
from pathlib import Path
from runtime.drama.assembly import assemble,probe
class AssemblyTests(unittest.TestCase):
 def test_mixed_silent_and_spoken_clips_have_finite_audio_exact_cuts_and_captions(self):
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=24:d=1','-c:v','libx264',str(folder/'silent.mp4')],check=True)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=red:s=64x64:r=24:d=1','-f','lavfi','-i','sine=frequency=500:duration=1','-c:v','libx264','-c:a','aac',str(folder/'spoken.mp4')],check=True)
   p={'burnCaptions':False,'aspectRatio':'9:16','fictionNotice':'AI 가상 드라마','endingCard':'다음 편','scenes':[{'id':'s1','video':'silent.mp4','editDuration':.5,'dialogue':''},{'id':'s2','dubbedVideo':'spoken.mp4','editDuration':.5,'dialogue':'짧은 대사','voiceover':True}]}
   result=assemble(p,folder,False,lambda *a:None);self.assertAlmostEqual(1,result['duration'],delta=.1);self.assertEqual((720,1280),(result['width'],result['height']))
   self.assertTrue(result['cuts'][0]['addedSilentAudio']);self.assertFalse(result['cuts'][1]['addedSilentAudio'])
   self.assertIn('무전 · 짧은 대사',(folder/result['subtitles']).read_text());self.assertIn('AI 가상 드라마',(folder/result['captionSource']).read_text());self.assertTrue(result['decodedThroughEOF']);self.assertTrue((folder/'spoken.mp4').exists())
 def test_trimming_cannot_cut_off_timed_dialogue(self):
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d);subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=24:d=1',str(folder/'a.mp4')],check=True)
   p={'scenes':[{'id':'s1','dubbedVideo':'a.mp4','editDuration':.5,'voiceMeta':{'turns':[{'start':0,'duration':.9}]}}]}
   with self.assertRaisesRegex(ValueError,'잘리는'):assemble(p,folder,False,lambda *a:None)

 def test_many_editorial_cuts_do_not_accumulate_aac_encoder_padding(self):
  import io,warnings
  import numpy as np
  from scipy.io import wavfile
  from scipy.signal import correlate
  def pcm(file):
   data=subprocess.check_output(['ffmpeg','-v','error','-i',str(file),'-vn','-ar','16000','-ac','1','-f','s16le','pipe:1'])
   return np.frombuffer(data,dtype='<i2').astype(float)
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d);x=np.zeros(8000,dtype=np.int16);x[400:6000]=(np.random.default_rng(8).standard_normal(5600)*2500).astype(np.int16);wavfile.write(folder/'pulse.wav',16000,x)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=24:d=0.5','-i',str(folder/'pulse.wav'),'-c:v','libx264','-c:a','aac','-t','0.5',str(folder/'source.mp4')],check=True,capture_output=True)
   p={'burnCaptions':False,'scenes':[{'id':str(i),'dubbedVideo':'source.mp4','editDuration':.5}for i in range(12)]}
   result=assemble(p,folder,False,lambda *a:None);master=pcm(folder/result['video']);source=pcm(folder/'source.mp4')[:7000]
   offsets=[]
   for i in range(12):
    start=max(0,int((i*.5-.06)*16000));seg=master[start:int((i*.5+.56)*16000)];lag=np.argmax(correlate(seg,source,mode='valid',method='fft'));offset=(start+lag)/16000-i*.5;offsets.append(offset)
   self.assertLess(max(abs(v)for v in offsets),.003,offsets)
   self.assertTrue(result['perCutAACPaddingRemoved'])

 def test_separate_soundtrack_keeps_dialogue_and_starts_at_requested_time(self):
  import numpy as np
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=s=64x64:r=24:d=1','-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264','-c:a','aac','-t','1',str(folder/'clip.mp4')],check=True)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=1200:duration=0.2',str(folder/'effect.wav')],check=True)
   p={'burnCaptions':False,'scenes':[{'id':'s1','dubbedVideo':'clip.mp4','editDuration':1,'soundTrack':'effect.wav','soundGainDb':-6,'soundStart':.4}]}
   result=assemble(p,folder,False,lambda *a:None)
   samples=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(folder/result['video']),'-ar','16000','-ac','1','-f','s16le','pipe:1']),dtype='<i2').astype(float)
   def energy(start,end,hz):
    y=samples[int(start*16000):int(end*16000)];t=np.arange(len(y))/16000
    return abs(np.dot(y,np.exp(-2j*np.pi*hz*t)))/len(y)
   self.assertGreater(energy(.43,.57,1200),energy(.1,.3,1200)*10)
   self.assertGreater(energy(.43,.57,440),100)
   self.assertEqual('effect.wav',result['cuts'][0]['soundTrack']);self.assertAlmostEqual(1,result['duration'],delta=.05)

 def test_sound_mixer_compensates_limiter_delay_without_new_ffmpeg_options(self):
  import array,wave
  from runtime.drama.soundtrack import mix_filter
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d);samples=array.array('h',[0]*48000);samples[12000]=8192
   for name,values in [('voice.wav',samples),('music.wav',array.array('h',[0]*48000))]:
    with wave.open(str(folder/name),'wb')as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000);f.writeframes(values.tobytes())
   output=subprocess.check_output(['ffmpeg','-v','error','-i',str(folder/'voice.wav'),'-i',str(folder/'music.wav'),'-filter_complex',mix_filter({},1),'-map','[mixed]','-ar','48000','-ac','1','-f','s16le','pipe:1'])
   result=array.array('h');result.frombytes(output);self.assertEqual(48000,len(result));peak=max(range(len(result)),key=lambda i:abs(result[i]));self.assertLessEqual(abs(peak-12000),1)

class NativeCaptionTests(unittest.TestCase):
 def test_native_captions_follow_generated_audio_and_reject_stale_bindings(self):
  import subprocess,json,tempfile
  from pathlib import Path
  from runtime.drama.assembly import assemble
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d);src=folder/'source.mp4'
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=black:s=64x64:r=24:d=2','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','2','-c:v','libx264','-c:a','aac',str(src)],check=True)
   scene={'id':'s1','video':'source.mp4','dubbedVideo':'source.mp4','dialogue':'감자: 가자.','editDuration':2,'voiceMeta':{'turns':[{'actorId':'p','text':'가자.','start':0,'duration':.5}]},'videoMeta':{'nativeAudio':True,'nativeDialogueTiming':{'status':'aligned','sourceVideo':'source.mp4','turns':[{'actorId':'p','text':'가자.','start':1,'duration':.5}]}}}
   p={'actors':[],'scenes':[scene],'burnCaptions':False}
   result=assemble(p,folder,False,lambda *a:None);self.assertIn('00:00:01,000 --> 00:00:01,500',(folder/result['subtitles']).read_text());self.assertEqual(0,scene['voiceMeta']['turns'][0]['start'])
   scene['videoMeta']['nativeDialogueTiming']['sourceVideo']='old.mp4';result=assemble(p,folder,False,lambda *a:None);self.assertIn('00:00:00,000 --> 00:00:00,500',(folder/result['subtitles']).read_text())
