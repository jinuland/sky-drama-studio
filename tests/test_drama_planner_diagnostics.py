import json,os,shutil,stat,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from runtime.drama.planner_diagnostics import record_output,record_failure,archive_output,write_private
from runtime.drama.story_contract import PlanValidationError,validate_plan_prose

class PlannerDiagnosticTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.project='a'*32;self.job='b'*32;self.context={'projectId':self.project,'jobId':self.job}
  (self.root/self.project).mkdir();self.folder=self.root/'task';self.folder.mkdir()
 def plan(self):return {'title':'아침 출근','synopsis':'출근길을 따라갑니다.','actors':[],'scenes':[{'title':'도착','description':'회사에 도착합니다.','actorIds':[],'dialogue':''}]}
 def test_validation_records_exact_field_and_reason_without_weakening_checks(self):
  for value,reason in [(None,'not_string'),(' ','empty'),('Arrival','no_korean')]:
   plan=self.plan();plan['scenes'][0]['title']=value
   with self.subTest(reason=reason),self.assertRaises(PlanValidationError)as caught:validate_plan_prose(plan)
   self.assertEqual('scenes[0].title',caught.exception.field);self.assertEqual(reason,caught.exception.reason)
   self.assertIn('1번 장면 제목',str(caught.exception))
 def test_full_output_and_failure_survive_task_cleanup_and_stay_out_of_shared_logs(self):
  raw=json.dumps(self.plan(),ensure_ascii=False)+'\nPRIVATE_TEST_OUTPUT'
  with patch.dict(os.environ,{'SCENE_TASK_DIR':str(self.folder)}):record_output(raw,'planner-test')
  record_failure(self.folder,PlanValidationError('scenes[0].title','no_korean','1번 장면 제목'))
  with self.assertLogs('scene.planner',level='INFO')as logs:target=archive_output(self.folder,self.root,self.context)
  shutil.rmtree(self.folder)
  self.assertEqual(raw,(target/'raw-plan.txt').read_text())
  data=json.loads((target/'plan-diagnostic.json').read_text());self.assertEqual(self.job,data['jobId']);self.assertEqual('failed',data['status']);self.assertEqual('scenes[0].title',data['error']['field'])
  self.assertNotIn('PRIVATE_TEST_OUTPUT',' '.join(logs.output));self.assertIn(self.job,' '.join(logs.output))
  self.assertEqual(0o700,stat.S_IMODE(target.stat().st_mode))
  for file in target.iterdir():self.assertEqual(0o600,stat.S_IMODE(file.stat().st_mode))
 def test_archive_rejects_paths_and_does_not_recreate_deleted_projects(self):
  with self.assertRaises(ValueError):archive_output(self.folder,self.root,{'projectId':'../escape','jobId':self.job})
  shutil.rmtree(self.root/self.project)
  with self.assertRaises(FileNotFoundError):archive_output(self.folder,self.root,self.context)
  self.assertFalse((self.root/self.project).exists())
 def run_fake_child(self,failed):
  from runtime.drama.inference import Inference
  raw=json.dumps(self.plan(),ensure_ascii=False);task_folders=[]
  def child(command,**kwargs):
   request=json.loads(Path(command[-1]).read_text());folder=Path(request['folder']);task_folders.append(folder)
   self.assertEqual(self.context,request['diagnosticContext'])
   with patch.dict(os.environ,{'SCENE_TASK_DIR':str(folder)}):record_output(raw,'planner-test')
   if failed:
    error=PlanValidationError('title','no_korean','작품 제목');record_failure(folder,error);write_private(folder/'error.json',json.dumps({'error':str(error)}))
   else:write_private(folder/'result.json',json.dumps(self.plan(),ensure_ascii=False))
   return SimpleNamespace(poll=lambda:1 if failed else 0,returncode=1 if failed else 0)
  with patch.dict(os.environ,{'SCENE_DATA':str(self.root)}),patch('subprocess.Popen',side_effect=child):
   if failed:
    with self.assertRaises(RuntimeError):Inference().plan('출근길을 걷는 이야기입니다.','휴먼 드라마',lambda *args:None,diagnostic_context=self.context)
   else:self.assertEqual(self.plan(),Inference().plan('출근길을 걷는 이야기입니다.','휴먼 드라마',lambda *args:None,diagnostic_context=self.context))
  target=self.root/self.project/'.diagnostics'/self.job
  self.assertEqual(raw,(target/'raw-plan.txt').read_text());self.assertEqual(failed,task_folders[0].exists())
  self.assertEqual('failed'if failed else'completed',json.loads((target/'plan-diagnostic.json').read_text())['status'])
 def test_parent_archives_failed_output_before_raising(self):self.run_fake_child(True)
 def test_parent_retains_successful_output_after_temporary_files_are_removed(self):self.run_fake_child(False)
 def test_hosted_response_audit_contains_output_and_validation_field(self):
  from runtime.drama.bedrock_planner import plan
  value=self.plan();value['title']='Morning';response={'stopReason':'end_turn','output':{'message':{'content':[{'text':json.dumps(value,ensure_ascii=False)}]}}}
  with patch('runtime.drama.bedrock_planner.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout=json.dumps(response),stderr='')):
   with self.assertRaises(PlanValidationError):plan('출근길 이야기','휴먼 드라마',self.folder,lambda *args:None,'bedrock_gpt_sol',diagnostic_context=self.context)
  audit_file=next(self.folder.glob('*-response.json'));audit=json.loads(audit_file.read_text())
  self.assertEqual('title',audit['validation']['field']);self.assertEqual('no_korean',audit['validation']['reason']);self.assertEqual(self.context,audit['diagnosticContext'])
  self.assertEqual(value,json.loads(audit['text']));self.assertEqual(0o600,stat.S_IMODE(audit_file.stat().st_mode))

if __name__=='__main__':unittest.main()
