import unittest
from runtime.drama.planner_repair import validate_or_repair
from runtime.drama.story_contract import PlanValidationError

class PlannerRepairTests(unittest.TestCase):
 def plan(self):return {'title':'The Old Letter','synopsis':'편지를 발견하는 이야기','actors':[],'scenes':[{'title':'발견','description':'책상에 놓인 편지를 발견한다.','actorIds':[],'dialogue':''}]}
 def test_only_invalid_field_changes_and_original_is_preserved(self):
  source=self.plan();calls=[]
  def repair(field,text):calls.append((field,text));return '오래된 편지'
  result,audit=validate_or_repair(source,repair)
  self.assertEqual([('title','The Old Letter')],calls)
  self.assertEqual('The Old Letter',source['title']);self.assertEqual('오래된 편지',result['title'])
  self.assertEqual(source['scenes'],result['scenes']);self.assertEqual('title',audit[0]['field'])
 def test_repair_does_not_bypass_language_validation_or_loop(self):
  calls=[]
  with self.assertRaises(PlanValidationError):validate_or_repair(self.plan(),lambda *args:calls.append(args)or'Still English')
  self.assertEqual(1,len(calls))
 def test_valid_plan_never_invokes_model_repair(self):
  source=self.plan();source['title']='오래된 편지'
  result,audit=validate_or_repair(source,lambda *args:self.fail('Unexpected model call'))
  self.assertEqual(source,result);self.assertEqual([],audit)

class VoiceDefaultsTests(unittest.TestCase):
 def test_optional_empty_voice_fields_use_a_real_reference_script(self):
  import tempfile,pathlib
  from unittest.mock import patch
  from runtime.drama.audio_pipeline import design_voices,REFERENCE_TEXT
  project={'actors':[{'id':'a1','name':'민서','kind':'human','visualPrompt':'fictional adult woman','voiceDescription':'','voiceReferenceScript':''}]}
  def invoke(folder,payload,progress):
   pathlib.Path(payload['output']).write_bytes(b'fake-wave-for-hash');return {'duration':1}
  with tempfile.TemporaryDirectory()as tmp,patch('runtime.drama.audio_pipeline.invoke',side_effect=invoke)as mock:
   design_voices(project,pathlib.Path(tmp),lambda *_:None,lambda _:None)
  payload=mock.call_args.args[1];self.assertEqual(REFERENCE_TEXT,payload['text']);self.assertIn('native Korean',payload['instruct'])
