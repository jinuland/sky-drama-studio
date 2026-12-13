import unittest
from runtime.drama.video_timing import frame_count,generation_seconds
from runtime.drama.conversation import dialogue_turns
from runtime.drama.characters import is_human,can_speak
from runtime.drama.bedrock_planner import validate_runtime_budget
class LongShotTests(unittest.TestCase):
 def test_twelve_second_sources_cover_the_edit_on_native_grid(self):
  self.assertEqual(294,frame_count(12));self.assertGreaterEqual(frame_count(15)/24,15)
  self.assertEqual(5,frame_count(12)%17)
  for bad in (0,16,float('nan')):
   with self.assertRaises(ValueError):frame_count(bad)
 def test_creature_speech_does_not_enable_human_face_scoring(self):
  a={'id':'p','name':'감자','kind':'creature'}
  self.assertTrue(can_speak(a));self.assertFalse(is_human(a))
  self.assertEqual('p',dialogue_turns({'actors':[a]},{'actorIds':['p'],'dialogue':'감자: 토요일이다!'})[0]['actorId'])
 def test_minute_can_be_five_twelve_second_scenes(self):
  validate_runtime_budget({'scenes':[{'editDuration':12}for _ in range(5)]},60)
  self.assertEqual(12,generation_seconds({'editDuration':12,'duration':5.04}))

 def test_comparison_reuses_identical_audio_despite_source_frame_rounding(self):
  import tempfile
  from pathlib import Path
  from unittest.mock import patch
  from runtime.drama.fasth3 import prepare
  from runtime.drama.inference import ALL_MODELS
  from runtime.drama.performance import performance_key
  a={'id':'p','name':'감자','kind':'creature','portrait':'p.png','visualPrompt':'One leaf potato.','voiceReference':'ref.wav','voiceReferenceHash':'hash','voiceVersion':1}
  scene={'id':'s1','actorIds':['p'],'dialogue':'감자: 토요일이다!','generationDuration':12,'editDuration':12,'duration':12.25,'image':'frame.png','seed':1,'voiceAudio':'same.wav','voiceCheck':{'status':'matched'}}
  scene['voiceMeta']={'referenceHash':'hash','voiceVersion':1,'model':ALL_MODELS['fish_s2'],'performanceKey':performance_key(scene),'text':'토요일이다!','alignedDuration':12,'duration':2}
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d);(folder/'same.wav').touch()
   with patch('runtime.drama.fasth3.design_voices'),patch('runtime.drama.fasth3.clone_dialogue',side_effect=AssertionError('comparison must not resynthesize')):
    payload,working,_,_=prepare({'actors':[a]},scene,folder,lambda *x:None,lambda *x:None)
   self.assertEqual(str(folder/'same.wav'),payload['audio']);self.assertEqual(294,payload['frames']);self.assertEqual(12,working['duration'])

 def test_nonhuman_review_does_not_run_a_human_detector_on_every_frame(self):
  from runtime.drama.identity import FaceChecker
  from unittest.mock import patch
  checker=FaceChecker()
  with patch.object(checker,'embeddings',side_effect=AssertionError('irrelevant human detector')):
   self.assertEqual('not_applicable',checker.check({},object())['status'])
   result=checker.check_sequence({},iter([object()for _ in range(294)]))
  self.assertEqual(294,result['scannedFrames']);self.assertIsNone(result['minimumCosine'])
