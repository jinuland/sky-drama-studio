import copy,json,tempfile,time,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from unittest.mock import patch
from runtime.drama.store import Store
from runtime.drama.accounts import Accounts
from runtime.drama.project_locks import ProjectLocks
from runtime.drama.episodes import create_episode,preserve_episode_cast

class SeriesLockTests(unittest.TestCase):
 def setUp(self):
  import runtime.drama.app as api
  self.api=api;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.store=Store(self.tmp.name);self.addCleanup(self.store.db.close)
  uid=Accounts(self.store).provision('owner','account-password');self.token='account:'+uid
  self.p=self.store.create(self.token,'원래 이야기와 마지막 상황입니다.','스릴러');self.p.update(title='숨길 제목',actors=[{'id':'a','name':'지민','portrait':'a.png','voiceReference':'a.wav','voiceVersion':3}],scenes=[{'id':'s1','title':'끝','description':'밤의 연구실','actorIds':['a']}]);self.store.put(self.p)
  for n in ['a.png','a.wav']:(Path(self.tmp.name)/self.p['id']/n).write_bytes(n.encode())
  for attr,value in [('store',self.store),('ACCESS_MODE','account'),('SECRET',''),('ORIGIN',''),('DATA',Path(self.tmp.name))]:
   p=patch.object(api,attr,value);p.start();self.addCleanup(p.stop)
  self.client=TestClient(api.app);self.client.post('/api/auth/login',json={'username':'owner','password':'account-password'})
 def test_hide_masks_list_media_reports_and_unlock_expires(self):
  url='/api/projects/'+self.p['id'];self.assertEqual(200,self.client.post(url+'/lock',json={'action':'hide','password':'project-secret','accountPassword':'account-password'}).status_code)
  self.assertEqual([],self.client.get('/api/projects').json()['projects'])
  vault=self.client.get('/api/vault').json();self.assertNotIn('숨길 제목',json.dumps(vault,ensure_ascii=False))
  for suffix in ['', '/media/a.png'] :self.assertEqual(423,self.client.get(url+suffix).status_code)
  (Path(self.tmp.name)/'evaluation-project.json').write_text(json.dumps({'project':self.p['id']}));self.assertEqual(404,self.client.get('/api/evaluation').status_code)
  self.assertEqual(403,self.client.post(url+'/lock',json={'action':'unlock','password':'wrong'}).status_code)
  self.assertEqual(200,self.client.post(url+'/lock',json={'action':'unlock','password':'project-secret'}).status_code)
  self.assertEqual(b'a.png',self.client.get(url+'/media/a.png').content)
  child=self.client.post(url+'/episodes',json={'scenario':'지민이 연구실 밖으로 나오는 다음 이야기입니다.'}).json()
  visible=self.client.get('/api/projects').json()['projects'];self.assertEqual([self.p['id']],[p['id']for p in visible]);self.assertTrue(visible[0]['protected']);self.assertEqual(2,len(child['episodes']))
  self.store.db.execute('UPDATE project_unlocks SET expires=?',(time.time()-1,));self.store.db.commit()
  self.assertEqual(423,self.client.get('/api/projects/'+child['id']).status_code)
  self.assertEqual(423,self.client.post(url+'/lock',json={'action':'hide','password':'new-secret','accountPassword':'account-password'}).status_code)
 def test_whole_vault_unlock_persists_until_explicit_lock_in_all_owner_sessions(self):
  locks=ProjectLocks(self.store);locks.configure(self.p,'project-secret')
  pending=self.store.create(self.token,'이어지는 다른 이야기의 충분한 내용입니다.','스릴러');locks.hide_pending(pending)
  child,_=create_episode(self.store,self.p,self.token,'숨겨진 시리즈의 두 번째 이야기입니다.')
  other_id=Accounts(self.store).provision('other','other-password')
  other_project=self.store.create('account:'+other_id,'다른 계정의 비공개 이야기입니다.','스릴러');locks.hide_pending(other_project)
  url='/api/vault/visibility'
  self.assertEqual(403,self.client.post(url,json={'action':'show','accountPassword':'wrong'}).status_code)
  self.assertEqual(2,self.client.get('/api/projects').json()['hiddenCount'])
  response=self.client.post(url,json={'action':'show','accountPassword':'account-password'})
  self.assertEqual(200,response.status_code);data=response.json();self.assertEqual(0,data['hiddenCount']);self.assertEqual(2,data['lockedCount'])
  self.assertEqual({self.p['id'],pending['id']},{p['id']for p in data['projects']})
  self.assertEqual(200,self.client.get('/api/projects/'+child['id']).status_code)
  self.assertEqual(200,self.client.get('/api/projects/'+self.p['id']+'/media/a.png').status_code)
  self.assertEqual(404,self.client.get('/api/projects/'+other_project['id']).status_code)
  self.assertIsNone(locks.row(pending)[0]);self.assertTrue(locks.row(self.p)[0])
  second=TestClient(self.api.app);second.post('/api/auth/login',json={'username':'owner','password':'account-password'})
  self.assertEqual(2,len(second.get('/api/projects').json()['projects']))
  self.assertEqual(200,second.get('/api/projects/'+child['id']).status_code)
  self.assertFalse(locks.allowed(other_project,self.client.cookies.get('scene_auth')))
  with patch('runtime.drama.project_locks.time.time',return_value=time.time()+1800):
   self.assertEqual(200,second.get('/api/projects/'+child['id']).status_code)
  self.assertEqual([],self.client.post(url,json={'action':'hide'}).json()['projects'])
  self.assertEqual([],second.get('/api/projects').json()['projects'])
  for key in [self.p['id'],pending['id'],child['id']]:self.assertEqual(423,self.client.get('/api/projects/'+key).status_code)
  self.assertEqual(423,self.client.get('/api/projects/'+self.p['id']+'/media/a.png').status_code)
  self.client.post(url,json={'action':'show','accountPassword':'account-password'})
  self.store.db.execute('UPDATE project_unlocks SET expires=?',(time.time()-1,));self.store.db.commit()
  self.assertEqual(2,len(self.client.get('/api/projects').json()['projects']))
  self.assertEqual(200,self.client.get('/api/projects/'+child['id']).status_code)
 def test_pending_password_setup_requires_account_password(self):
  ProjectLocks(self.store).hide_pending(self.p);url='/api/projects/'+self.p['id']+'/lock'
  self.assertEqual(403,self.client.post(url,json={'action':'hide','password':'new-secret','accountPassword':'wrong'}).status_code)
  self.assertEqual(200,self.client.post(url,json={'action':'hide','password':'new-secret','accountPassword':'account-password'}).status_code)
  data=self.client.get('/api/vault').json();self.assertTrue(data['projects'][0]['passwordSet'])
  other=TestClient(self.api.app);uid=Accounts(self.store).provision('other','other-password');other.post('/api/auth/login',json={'username':'other','password':'other-password'})
  self.assertEqual([],other.get('/api/vault').json()['projects']);self.assertEqual(404,other.post(url,json={'action':'unlock','password':'new-secret'}).status_code)
 def test_episode_preserves_original_and_cast_ids_but_allows_new_people(self):
  original=copy.deepcopy(self.store.get(self.p['id']));p,files=create_episode(self.store,self.p,self.token,'다음 편에서 새 동료가 등장하는 이야기입니다.')
  self.assertEqual(original,self.store.get(self.p['id']));self.assertEqual(2,p['episodeNumber']);self.assertEqual(3,p['actors'][0]['voiceVersion'])
  self.assertEqual(b'a.png',(Path(self.tmp.name)/p['id']/'a.png').read_bytes());self.assertEqual([],p['scenes'])
  plan={'actors':[{'id':'changed','name':'지민'},{'id':'a','name':'은서'}],'scenes':[{'actorIds':['changed','a']}]}
  plan=preserve_episode_cast(plan,p);self.assertEqual(['a','new_a'],plan['scenes'][0]['actorIds']);self.assertEqual(3,plan['actors'][0]['voiceVersion'])
  p3,_=create_episode(self.store,p,self.token,'3편에서 이어지는 충분히 긴 이야기입니다.');self.assertEqual(3,p3['episodeNumber'])

class VoiceCandidateTests(unittest.TestCase):
 def test_candidates_preserve_selected_reference_until_explicit_selection(self):
  from runtime.drama.voice_candidates import generate_voice_candidate,select_voice
  p={'actors':[],'scenes':[{'id':'s1','actorIds':['a'],'voiceAudio':'old.wav'},{'id':'s2','actorIds':['b'],'voiceAudio':'other.wav'}]}
  actor={'id':'a','name':'지민','voiceReference':'old.wav','voiceVersion':3};p['actors']=[actor]
  def design(mini,*args):mini['actors'][0].update(voiceReference='new.wav',voiceReferenceHash='new-hash',voiceVersion=1)
  with patch('runtime.drama.voice_candidates.design_voices',side_effect=design):generate_voice_candidate(p,actor,'차분한 여성 목소리',Path('.'),lambda *a:None,lambda p:None)
  self.assertEqual('old.wav',actor['voiceReference']);self.assertEqual('old.wav',p['scenes'][0]['voiceAudio'])
  select_voice(p,actor,'new.wav');self.assertEqual(4,actor['voiceVersion']);self.assertNotIn('voiceAudio',p['scenes'][0]);self.assertEqual('other.wav',p['scenes'][1]['voiceAudio'])
  self.assertTrue(any(c['voiceReference']=='old.wav'for c in actor['voiceCandidates']))
