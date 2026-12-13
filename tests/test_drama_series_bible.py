import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from fastapi.testclient import TestClient
from runtime.drama.store import Store
from runtime.drama.accounts import Accounts
from runtime.drama.series_bible import save,view,planning_context,add_conversation,propose,FIELDS
from runtime.drama.episodes import create_episode

class SeriesBibleTests(unittest.TestCase):
 def setUp(self):
  import runtime.drama.app as api
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.store=Store(self.tmp.name);self.addCleanup(self.store.db.close);self.api=api
  self.uid=Accounts(self.store).provision('world-owner','account-password');self.token='account:'+self.uid
  self.p=self.store.create(self.token,'토요일에 친구와 마트에서 이상한 먼지를 발견한다.','코미디')
  self.p.update(actors=[{'id':'potato','name':'주인공 감자','kind':'creature','portrait':'potato.png','voiceReference':'potato.wav'}],scenes=[{'id':'s1','image':'keep.png','video':'keep.mp4'}]);self.store.put(self.p)
  for n in ['potato.png','potato.wav']:(Path(self.tmp.name)/self.p['id']/n).write_bytes(n.encode())
  for attr,value in [('store',self.store),('ACCESS_MODE','account'),('SECRET',''),('ORIGIN',''),('DATA',Path(self.tmp.name))]:
   p=patch.object(api,attr,value);p.start();self.addCleanup(p.stop)
  p=patch.object(api,'backup');p.start();self.addCleanup(p.stop)
  self.client=TestClient(api.app);self.client.post('/api/auth/login',json={'username':'world-owner','password':'account-password'});self.base='/api/projects/'+self.p['id']
 def data(self,revision=0):return {**{k:''for k in FIELDS},'revision':revision,'title':'채소 월드','worldRules':'땅속 포털. 바이러스 원인 미정.'}
 def test_shared_version_conflict_and_media_preservation(self):
  r=self.client.put(self.base+'/series-bible',json=self.data());self.assertEqual(200,r.status_code,r.text)
  child,_=create_episode(self.store,self.store.get(self.p['id']),self.token,'마트의 오염 소식을 신문에서 발견하는 두 번째 이야기.')
  self.assertIn('바이러스 원인 미정',planning_context(self.store,child));self.assertEqual(1,view(self.store,child)['revision'])
  self.assertEqual(409,self.client.put(self.base+'/series-bible',json=self.data()).status_code)
  r=self.client.put('/api/projects/'+child['id']+'/series-bible',json={**self.data(1),'openQuestions':'나이와 이름 미정'});self.assertEqual(200,r.status_code)
  self.assertEqual(2,view(self.store,self.p)['revision']);self.assertEqual('keep.mp4',self.store.get(self.p['id'])['scenes'][0]['video']);self.assertEqual(2,len(view(self.store,self.p)['history']))
 def test_conversation_preserved_before_model_and_never_auto_applied(self):
  text='감자 친구들은 보호구역에 살고 마트에서 먼지를 발견한다. 이름과 나이는 아직 정하지 않았다.'
  r=self.client.post(self.base+'/world-conversations',json={'text':text});self.assertEqual(202,r.status_code,r.text)
  self.assertEqual(text,view(self.store,self.p)['conversations'][0]['text']);self.assertEqual(0,view(self.store,self.p)['revision'])
  job=self.store.next(cloud_only=True);self.assertEqual('world_proposal',job['kind'])
  self.assertIsNone(self.store.next(cloud_only=False))
  result={'bible':{k:'미정'for k in FIELDS},'changes':['보호구역 설정 추가'],'conflicts':[],'episodeScenario':'마트에서 먼지를 발견한다.'}
  client=MagicMock();client.converse.return_value={'stopReason':'end_turn','output':{'message':{'content':[{'text':json.dumps(result)}]}}}
  with patch('boto3.client',return_value=client):propose(self.store,self.p,r.json()['conversationId'],lambda *a:None)
  b=view(self.store,self.p);self.assertEqual(0,b['revision']);self.assertEqual(result,b['conversations'][0]['proposal']);self.assertEqual(text,b['conversations'][0]['text'])
 def test_seasons_cast_reference_and_existing_episode_independence(self):
  self.assertEqual(200,self.client.post(self.base+'/shared-cast').status_code)
  r=self.client.post(self.base+'/episodes',json={'scenario':'마트의 오염을 발견한 뒤 이어지는 두 번째 편.','seasonNumber':2});self.assertEqual(201,r.status_code,r.text)
  p=r.json();self.assertEqual((2,1),(p['seasonNumber'],p['episodeNumber']));self.assertEqual('creature',p['actors'][0]['kind']);self.assertEqual(b'potato.png',(Path(self.tmp.name)/p['id']/'potato.png').read_bytes())
  r2=self.client.post('/api/projects/'+p['id']+'/episodes',json={'scenario':'시즌 2의 다음 이야기가 시작된다.','seasonNumber':2});self.assertEqual(2,r2.json()['episodeNumber'])
  self.assertEqual('keep.mp4',self.store.get(self.p['id'])['scenes'][0]['video'])
 def test_existing_episode_draft_can_refresh_latest_cast_but_produced_episode_is_preserved(self):
  child,_=create_episode(self.store,self.p,self.token,'이어지는 두 번째 편의 이야기 초안입니다.')
  child['actors'].append({'id':'onion','name':'새 양파','kind':'creature'});self.store.put(child)
  source=self.store.get(self.p['id']);source['actors'][0]['portrait']='latest.png';(self.store.root/source['id']/'latest.png').write_bytes(b'latest');self.store.put(source)
  self.client.post(self.base+'/shared-cast')
  response=self.client.post('/api/projects/'+child['id']+'/shared-cast/import');self.assertEqual(200,response.status_code,response.text)
  self.assertIn('새 양파',[a['name']for a in response.json()['actors']]);self.assertFalse(response.json()['castLocked'])
  self.assertEqual('latest.png',response.json()['actors'][0]['portrait']);self.assertEqual(b'latest',(self.store.root/child['id']/'latest.png').read_bytes());self.assertEqual('s1',response.json()['episodeContext']['ending'][0]['id'])
  self.assertEqual(409,self.client.post(self.base+'/shared-cast/import').status_code);self.assertEqual('keep.mp4',self.store.get(self.p['id'])['scenes'][0]['video'])
 def test_other_account_cannot_read_or_mutate_bible(self):
  Accounts(self.store).provision('other','other-password');c=TestClient(self.api.app);c.post('/api/auth/login',json={'username':'other','password':'other-password'})
  for suffix,method,body in [('/series-bible','put',self.data()),('/world-conversations','post',{'text':'다른 사람 세계관을 바꾸는 원문입니다.'}),('/shared-cast','post',{})]:self.assertEqual(404,getattr(c,method)(self.base+suffix,json=body).status_code)
 def test_actual_episode_planner_reads_latest_canon_and_excludes_unapproved_conversation(self):
  save(self.store,self.p,self.data(),0)
  child,_=create_episode(self.store,self.store.get(self.p['id']),self.token,'마트 오염을 신문에서 알게 되는 다음 이야기.')
  save(self.store,self.p,{**self.data(),'worldRules':'최신 확정 규칙: 보호구역에는 버섯 가로등이 있다.'},1)
  add_conversation(self.store,self.p,'미승인 대화: 사실 여기는 달나라였다. 제안 전이므로 기획에 들어가면 안 된다.')
  job=self.store.enqueue(child['id'],'plan','',{'plannerModel':'bedrock_opus46'})
  plan={'title':'다음 편','synopsis':'신문의 단서','actors':[{'id':'newid','name':'주인공 감자','kind':'human'}],'scenes':[{'id':'s1','actorIds':['newid'],'description':'신문을 본다.','dialogue':'','editDuration':5}]}
  with patch('runtime.drama.bedrock_planner.plan',return_value=plan)as model:self.api.run_job({**next(j for j in self.store.jobs(child['id'])if j['id']==job),'project':child['id']})
  prompt=model.call_args.args[0];self.assertIn('버섯 가로등',prompt);self.assertNotIn('달나라',prompt)
  generated=self.store.get(child['id']);self.assertEqual('potato',generated['actors'][0]['id']);self.assertEqual('creature',generated['actors'][0]['kind'])
 def test_proposal_stale_base_does_not_change_canon(self):
  root,record=add_conversation(self.store,self.p,'새 캐릭터가 등장하지만 아직 이름은 미정입니다.')
  save(self.store,self.p,self.data(),0)
  self.assertEqual(0,view(self.store,self.p)['conversations'][0]['basedOn']);self.assertEqual(1,view(self.store,self.p)['revision'])
