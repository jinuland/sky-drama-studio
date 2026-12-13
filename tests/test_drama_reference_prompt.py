import unittest
from runtime.drama.conversation import h3_reference_dialogue_prompt

class ReferencePromptTests(unittest.TestCase):
 def test_speaker_order_is_independent_of_visual_subject_order(self):
  actors=[{'id':'a','name':'감자'},{'id':'b','name':'고구마'},{'id':'c','name':'양파'}]
  turns=[{'actorId':'a','text':'가자!'},{'actorId':'c','text':'목록 있어.'}]
  p=h3_reference_dialogue_prompt(actors,turns,{'actorIds':['a','b','c']},'The playground.','They greet.','Track right.')
  definitions=p.split('summary:')[0];timeline=p.split('detailed_description:')[1].split('overall_soundscape:')[0]
  self.assertIn('<Audio 2> is the voice-timbre and delivery reference for <Subject 3> (S2)',definitions)
  self.assertIn('<Subject 3> (S2)',timeline)
  self.assertNotIn('<d>',definitions)
  self.assertEqual(1,p.count('<d>[Korean] 가자!</d>'))
  self.assertEqual(1,p.count('<d>[Korean] 목록 있어.</d>'))
  self.assertNotIn('fully_copy',p)
  self.assertIn('<Audio 2>: reference',p.split('retention_analysis:')[1].split('detailed_description:')[0])
 def test_combined_audio_keeps_dialogue_in_timeline_and_no_phantom_second_audio(self):
  actors=[{'id':'a','name':'감자'},{'id':'b','name':'양파'}]
  turns=[{'actorId':'a','text':'가자!','start':0,'duration':2},{'actorId':'b','text':'알았어.','start':2.2,'duration':1.5}]
  p=h3_reference_dialogue_prompt(actors,turns,{'actorIds':['a','b']},'Playground.','They greet.','Wide shot.',per_turn_audio=False)
  self.assertNotIn('<Audio 2>',p);self.assertNotIn('<d>',p.split('detailed_description:')[0])
  self.assertIn('2.200-3.700 second input segment',p);self.assertEqual(1,p.count('<d>[Korean] 알았어.</d>'))
