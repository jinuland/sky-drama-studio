import json,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from runtime.drama.accounts import Accounts
from runtime.drama.store import Store
from runtime.drama.project_locks import ProjectLocks
from runtime.drama.episodes import create_episode
from runtime.drama.deletion import purge_cloud

class FakeS3:
 def __init__(self,versioned=False,fail=False):self.versioned=versioned;self.fail=fail;self.objects=[];self.deleted=[];self.prefixes=[]
 def get_bucket_versioning(self,**kwargs):return {'Status':'Enabled'}if self.versioned else{}
 def get_paginator(self,kind):
  fake=self
  class Pages:
   def paginate(self,**kwargs):
    fake.prefixes.append(kwargs['Prefix']);objects=[o for o in fake.objects if o['Key'].startswith(kwargs['Prefix'])]
    yield ({'Versions':objects[:-1],'DeleteMarkers':objects[-1:]}if kind=='list_object_versions'else{'Contents':objects})
  return Pages()
 def delete_objects(self,**kwargs):
  if self.fail:return {'Errors':[{'Code':'AccessDenied'}]}
  batch=kwargs['Delete']['Objects'];assert len(batch)<=1000;self.deleted.extend(batch);return{}

class ProjectDeletionTests(unittest.TestCase):
 def setUp(self):
  import runtime.drama.app as api
  self.api=api;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.store=Store(self.tmp.name);self.addCleanup(self.store.db.close)
  self.uid=Accounts(self.store).provision('delete-owner','account-password');self.token='account:'+self.uid
  self.p=self.store.create(self.token,'연구실에서 오래된 비밀을 발견하는 충분한 이야기입니다.','스릴러');self.p['title']='삭제할 이야기';self.store.put(self.p)
  self.other=self.store.create(self.token,'남겨 둘 독립 프로젝트의 충분한 이야기입니다.','스릴러')
  for attr,value in [('store',self.store),('ACCESS_MODE','account'),('SECRET',''),('ORIGIN',''),('DATA',Path(self.tmp.name))]:
   mock=patch.object(api,attr,value);mock.start();self.addCleanup(mock.stop)
  mock=patch.dict(os.environ,{'SCENE_BUCKET':'test-bucket'});mock.start();self.addCleanup(mock.stop)
  self.cloud=FakeS3();mock=patch.dict('sys.modules',{'boto3':SimpleNamespace(client=lambda name:self.cloud)});mock.start();self.addCleanup(mock.stop)
  self.client=TestClient(api.app);self.client.post('/api/auth/login',json={'username':'delete-owner','password':'account-password'})
  self.url='/api/projects/'+self.p['id'];self.preview=self.client.get(self.url+'/deletion').json()
 def body(self,preview=None):
  data=preview or self.client.get(self.url+'/deletion').json()
  return {'confirmTitle':data['title'],'projectIds':[p['id']for p in data['projects']]}
 def test_deletes_series_and_all_local_cloud_resources_but_keeps_other_projects_and_models(self):
  child,_=create_episode(self.store,self.p,self.token,'다음 편에 이어지는 충분히 긴 이야기입니다.')
  for p in [self.p,child,self.other]:
   folder=self.store.root/p['id'];(folder/'old-candidates').mkdir();(folder/'old-candidates'/'unused.wav').write_bytes(b'old');(folder/'final.mp4').write_bytes(b'film')
   self.cloud.objects.append({'Key':'artifacts/'+p['id']+'/obsolete.png'})
  (self.store.root/'models').mkdir();(self.store.root/'models'/'shared.bin').write_bytes(b'model')
  (self.store.root/'showcase.json').write_text(json.dumps({'project':self.p['id']}))
  job=self.store.enqueue(self.p['id'],'image');self.store.job_update(job,'done')
  locks=ProjectLocks(self.store);locks.hide_pending(self.p)
  self.client.post('/api/vault/visibility',json={'action':'show','accountPassword':'account-password'})
  response=self.client.request('DELETE',self.url,json=self.body());self.assertEqual(200,response.status_code)
  self.assertEqual({self.p['id'],child['id']},set(response.json()['deletedIds']))
  for p in [self.p,child]:
   self.assertFalse((self.store.root/p['id']).exists());self.assertEqual(404,self.client.get('/api/projects/'+p['id']).status_code)
  self.assertTrue((self.store.root/self.other['id']/'final.mp4').exists());self.assertTrue((self.store.root/'models/shared.bin').exists());self.assertFalse((self.store.root/'showcase.json').exists())
  self.assertEqual({'artifacts/'+p['id']+'/obsolete.png'for p in [self.p,child]},{o['Key']for o in self.cloud.deleted})
  for table in ['project_deletions','project_locks','project_unlocks','project_lock_failures','jobs']:self.assertEqual(0,self.store.db.execute('SELECT count(*) FROM '+table).fetchone()[0])
 def test_owner_lock_title_and_stale_scope_checks_do_not_delete_anything(self):
  stranger=TestClient(self.api.app);Accounts(self.store).provision('stranger','other-password');stranger.post('/api/auth/login',json={'username':'stranger','password':'other-password'})
  self.assertEqual(404,stranger.get(self.url+'/deletion').status_code)
  self.assertEqual(404,stranger.request('DELETE',self.url,json=self.body()).status_code)
  self.assertEqual(422,self.client.request('DELETE',self.url,json={**self.body(),'confirmTitle':'틀린 제목'}).status_code)
  self.assertEqual(409,self.client.request('DELETE',self.url,json={**self.body(),'projectIds':[self.p['id'],self.other['id']]}).status_code)
  ProjectLocks(self.store).hide_pending(self.p)
  self.assertEqual(423,self.client.request('DELETE',self.url,json=self.body(self.preview)).status_code)
  self.assertTrue((self.store.root/self.p['id']).exists());self.assertEqual([],self.cloud.deleted)
 def test_queued_work_on_an_episode_blocks_the_whole_deletion(self):
  child,_=create_episode(self.store,self.p,self.token,'다음 편에서 이어지는 충분히 긴 이야기입니다.')
  self.store.enqueue(child['id'],'image')
  self.assertTrue(self.client.get(self.url+'/deletion').json()['busy'])
  self.assertEqual(409,self.client.request('DELETE',self.url,json=self.body()).status_code)
  self.assertEqual(0,self.store.db.execute('SELECT count(*) FROM project_deletions').fetchone()[0])
  self.assertEqual([],self.cloud.deleted)
 def test_cloud_failure_keeps_local_data_blocks_late_saves_and_allows_retry(self):
  local=self.store.root/self.p['id']/'original.png';local.write_bytes(b'original')
  self.cloud.objects=[{'Key':'artifacts/'+self.p['id']+'/original.png'}];self.cloud.fail=True
  with self.assertLogs('scene',level='ERROR'):response=self.client.request('DELETE',self.url,json=self.body())
  self.assertEqual(502,response.status_code);self.assertEqual(b'original',local.read_bytes())
  with self.assertRaises(KeyError):self.store.put(self.p)
  with self.assertRaises(KeyError):self.store.enqueue(self.p['id'],'image')
  self.assertTrue(next(p for p in self.client.get('/api/projects').json()['projects']if p['id']==self.p['id'])['deleting'])
  self.cloud.fail=False;self.assertEqual(200,self.client.request('DELETE',self.url,json=self.body()).status_code)
  self.assertFalse(local.exists())
 def test_versioned_cloud_cleanup_includes_delete_markers_and_batches(self):
  cloud=FakeS3(versioned=True);prefix='artifacts/'+self.p['id']+'/'
  cloud.objects=[{'Key':prefix+str(i),'VersionId':str(i)}for i in range(1005)]
  purge_cloud(cloud,'test-bucket',[self.p['id']]);self.assertEqual(cloud.objects,cloud.deleted)

if __name__=='__main__':unittest.main()
