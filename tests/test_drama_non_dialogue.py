import copy,hashlib,json,subprocess,tempfile,unittest
from pathlib import Path
import numpy as np
from runtime.drama.non_dialogue import ensure_speech_free
from runtime.drama.assembly import assemble

def pcm(file):
 return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(file),'-vn','-ar','16000','-ac','1','-f','s16le','pipe:1']),dtype='<i2')

class NonDialogueTests(unittest.TestCase):
 def source(self,folder):
  p=folder/'native.mp4';subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=24:d=1','-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264','-c:a','aac','-t','1',str(p)],check=True,capture_output=True);return p
 def scene(self):return {'id':'s1','video':'native.mp4','dialogue':'','editDuration':1,'videoMeta':{'nativeAudio':True}}
 def test_native_audio_is_excluded_and_original_video_is_bit_exact(self):
  with tempfile.TemporaryDirectory()as d:
   f=Path(d);src=self.source(f);digest=hashlib.sha256(src.read_bytes()).hexdigest();s=self.scene();files=ensure_speech_free(s,f)
   self.assertGreater(np.max(np.abs(pcm(src))),100);self.assertEqual(0,np.max(np.abs(pcm(f/s['dubbedVideo']))));self.assertEqual(digest,hashlib.sha256(src.read_bytes()).hexdigest());self.assertFalse(s['dubMeta']['sourceNativeAudioIncluded'])
   def frames(p):return subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:v:0','-f','framemd5','pipe:1'])
   self.assertEqual(frames(src),frames(f/s['dubbedVideo']));self.assertIn(s['dubbedVideo'],files)
 def test_dialogue_video_is_never_replaced_by_silent_policy(self):
  s=self.scene();s['dialogue']='대사를 유지해.';before=copy.deepcopy(s)
  self.assertEqual([],ensure_speech_free(s,Path('/does-not-exist')));self.assertEqual(before,s)
 def test_rain_is_separate_procedural_audio_and_repeated_call_is_cached(self):
  with tempfile.TemporaryDirectory()as d:
   f=Path(d);self.source(f);s=self.scene();s['noDialogueSoundProfile']='rain';ensure_speech_free(s,f);name=s['dubbedVideo'];self.assertGreater(np.std(pcm(f/name)),50);self.assertEqual([],ensure_speech_free(s,f));self.assertEqual(name,s['dubbedVideo']);self.assertEqual('procedural noise/tones; no speech model, recording or native audio',s['dubMeta']['soundSource'])
   s['noDialogueSoundProfile']='silence';ensure_speech_free(s,f);self.assertNotEqual(name,s['dubbedVideo']);self.assertEqual(0,np.max(np.abs(pcm(f/s['dubbedVideo']))))
 def test_export_cannot_leak_legacy_native_soundtrack(self):
  with tempfile.TemporaryDirectory()as d:
   f=Path(d);self.source(f);s=self.scene();p={'burnCaptions':False,'scenes':[s]};r=assemble(p,f,False,lambda *a:None)
   self.assertEqual(0,np.max(np.abs(pcm(f/r['video']))));self.assertNotEqual('native.mp4',r['cuts'][0]['source']);self.assertTrue(r['safetyFiles'])
