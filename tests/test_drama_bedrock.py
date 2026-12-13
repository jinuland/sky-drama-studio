import json,tempfile,unittest
from pathlib import Path
from runtime.drama.bedrock_planner import parse_response,available,spec,validate_runtime_budget
from runtime.drama.store import Store
class BedrockTests(unittest.TestCase):
 def test_no_silent_rewrite_on_provider_filter_or_truncation(self):
  for stop in ('content_filtered','guardrail_intervened','max_tokens'):
   with self.assertRaises(ValueError):parse_response({'stopReason':stop,'output':{'message':{'content':[]}}})
  value={'title':'폭발 뒤의 명령'}
  self.assertEqual(value,parse_response({'stopReason':'end_turn','output':{'message':{'content':[{'text':json.dumps(value)}]}}}))
 def test_cloud_and_gpu_workers_claim_independent_jobs_once(self):
  with tempfile.TemporaryDirectory()as d:
   store=Store(d);self.addCleanup(store.db.close)
   p=store.create('u','시나리오를 구성한다.','스릴러');q=store.create('u','다른 시나리오이다.','스릴러')
   gpu=store.enqueue(p['id'],'image','s1');cloud=store.enqueue(q['id'],'plan','',{'plannerModel':'bedrock_gpt_sol'})
   self.assertEqual(cloud,store.next(cloud_only=True)['id']);self.assertEqual(gpu,store.next(cloud_only=False)['id']);self.assertIsNone(store.next())
 def test_unverified_cloud_models_are_not_advertised_ready(self):
  with tempfile.TemporaryDirectory()as d:
   self.assertEqual({},available(d));Path(d,'bedrock-planners-ready.json').write_text(json.dumps({'bedrock_gpt_sol':spec('bedrock_gpt_sol')}));self.assertIn('bedrock_gpt_sol',available(d))

 def test_actual_opus_style_short_plan_is_not_silently_accepted_as_a_minute(self):
  with self.assertRaisesRegex(ValueError,'46.5'):
   validate_runtime_budget({'scenes':[{'editDuration':3.875}for _ in range(12)]},60)
  validate_runtime_budget({'scenes':[{'editDuration':3}for _ in range(20)]},60)

 def test_minute_plan_has_room_for_bible_and_continuity_but_rejects_partial_output(self):
  from unittest.mock import patch
  from types import SimpleNamespace
  from runtime.drama.bedrock_planner import plan
  source='원문을 잘라서는 안 되는 채소 세계관과 1화 이야기'
  with tempfile.TemporaryDirectory()as d:
   response={'stopReason':'max_tokens','output':{'message':{'content':[{'text':'{"title":"아직 완성되지 않은 촬영안"'}]}}}
   with patch('runtime.drama.bedrock_planner.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout=json.dumps(response))):
    with self.assertRaisesRegex(ValueError,'토큰 한도'):plan(source,'코미디',d,lambda *a:None,'bedrock_opus46',target_duration=60)
   request=json.loads(next(Path(d).glob('*-request.json')).read_text());audit=json.loads(next(Path(d).glob('*-response.json')).read_text())
   self.assertGreaterEqual(request['inferenceConfig']['maxTokens'],24000);self.assertIn(source,request['messages'][0]['content'][0]['text']);self.assertEqual('failed',audit['validation']['status']);self.assertEqual(request['inferenceConfig'],audit['inferenceConfig'])

 def test_small_shortfall_extends_only_existing_silent_shots_and_is_disclosed(self):
  import copy
  from runtime.drama.bedrock_planner import extend_quiet_runtime
  value={'scenes':[{'editDuration':4,'dialogue':'원문 대사','description':'같은 사건'},{'editDuration':4,'dialogue':'','description':'같은 배경'},{'editDuration':4,'dialogue':'','description':'같은 반응'}]}
  before=copy.deepcopy(value);record=extend_quiet_runtime(value,13)
  validate_runtime_budget(value,13);self.assertIsNotNone(record);self.assertEqual(before['scenes'][0],value['scenes'][0]);self.assertTrue(value['warnings'])
  self.assertEqual([x['description']for x in before['scenes']],[x['description']for x in value['scenes']])
 def test_shortfall_without_silent_capacity_and_overlong_dialogue_remain_review_errors(self):
  from runtime.drama.bedrock_planner import extend_quiet_runtime
  value={'scenes':[{'editDuration':4,'dialogue':'긴 대사'}for _ in range(3)]}
  self.assertIsNone(extend_quiet_runtime(value,13))
  with self.assertRaises(ValueError):validate_runtime_budget(value,13)
  self.assertIsNone(extend_quiet_runtime(value,10));self.assertEqual([4,4,4],[s['editDuration']for s in value['scenes']])
