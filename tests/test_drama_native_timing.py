import unittest
from runtime.drama.native_timing import align_turns
class NativeTimingTests(unittest.TestCase):
 def test_actual_native_pauses_are_not_replaced_by_input_audio_windows(self):
  turns=[{'actorId':'p','text':'오늘 장보기는 우리가 맡자!'},{'actorId':'o','text':'목록은 내가 챙겼어.'}]
  words=[{'text':'오늘 장보기는 우리가 맞자.','timestamp':(1.,3.2)},{'text':'목록은 내가 챙겼어.','timestamp':(5.,7.)}]
  result=align_turns(turns,words)
  self.assertEqual([1.,5.],[x['start']for x in result['turns']]);self.assertEqual([2.2,2.],[x['duration']for x in result['turns']]);self.assertLess(result['normalizedKoreanCER'],.15)
 def test_repeated_or_missing_speech_is_not_hidden_by_forced_alignment(self):
  turns=[{'actorId':'p','text':'가자.'}]
  with self.assertRaises(ValueError):align_turns(turns,[{'text':'가자 가자 가자','timestamp':(0,4)}])
  with self.assertRaises(ValueError):align_turns(turns,[{'text':'가자','timestamp':(None,None)}])
