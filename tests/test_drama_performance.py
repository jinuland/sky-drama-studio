import unittest
from runtime.drama.performance import performance_key,for_line,fish_text
from runtime.drama.story_contract import plan_schema,PLAN_SYSTEM
from runtime.drama.prompting import video_prompt
class PerformanceTests(unittest.TestCase):
 def test_per_line_control_keeps_literal_script_and_actor_mapping(self):
  text='폭발입니다! 부상자 발생!';row={'actorId':'a','text':text,'emotion':'urgent','direction':'짧은 호흡, 부상자에 강세'};scene={'dialogueDirections':[row]}
  self.assertEqual(row,for_line(scene,'a',text));self.assertEqual({},for_line(scene,'b',text))
  actual=fish_text(text,row);self.assertTrue(actual.endswith(text));self.assertEqual(1,actual.count(text));self.assertIn('[in a hurry tone]',actual)
  first=performance_key(scene);row['emotion']='firm';self.assertNotEqual(first,performance_key(scene))
  self.assertEqual('',performance_key({}));self.assertEqual(text,fish_text(text,{}))
 def test_story_contract_requires_acting_and_video_prompt_does_not_repeat_script(self):
  self.assertIn('dialogueDirections',plan_schema()['properties']['scenes']['items']['required']);self.assertIn('감정',PLAN_SYSTEM)
  scene={'dialogue':'한서윤: 구조 요청해.','dialogueDirections':[{'actorId':'a','text':'구조 요청해.','emotion':'firm','direction':'불안을 누르는 명령'}]}
  result=video_prompt(scene,'minimax_h3',actors=[{'id':'a','name':'한서윤'}],text='구조 요청해.')
  self.assertEqual(1,result['prompt'].count('구조 요청해.'));self.assertNotIn('불안을 누르는 명령',result['prompt'])
  self.assertIn('Firm precise delivery',result['prompt']);self.assertEqual(scene['dialogueDirections'],result['dialogueDirections'])
 def test_free_form_notes_cannot_become_spoken_text_or_duplicate_quotes(self):
  line='묻지 말라우. 따르기나 하라우.'
  row={'actorId':'a','text':line,'emotion':'angry','direction':'‘묻지 말라우’를 짧게 끊고 잠깐 멈춘 뒤 명령.'}
  self.assertEqual('[angry]'+line,fish_text(line,row))
  scene={'dialogueDirections':[row]}
  prompt=video_prompt(scene,'minimax_h3',actors=[{'id':'a','name':'리철성'}],text=line)['prompt']
  self.assertEqual(1,prompt.count('묻지 말라우'));self.assertNotIn(row['direction'],prompt)
