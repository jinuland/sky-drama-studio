import importlib,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from runtime.drama.store import Store
from runtime.drama.accounts import Accounts

class AccountBoundaryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.api=importlib.import_module('runtime.drama.app');self.store=Store(self.tmp.name);self.addCleanup(self.store.db.close)
  self.p=self.store.create('legacy-browser','기존 프로젝트의 긴 이야기입니다.','휴먼 드라마')
  (Path(self.tmp.name)/self.p['id']/'frame.png').write_bytes(b'private-media')
  self.accounts=Accounts(self.store);uid=self.accounts.provision('owner','example-test-password');self.accounts.migrate_all(uid)
  self.accounts.provision('other','another-test-password')
  for attr,value in [('store',self.store),('ACCESS_MODE','account'),('SECRET',''),('ORIGIN',''),('DATA',Path(self.tmp.name))]:
   p=patch.object(self.api,attr,value);p.start();self.addCleanup(p.stop)
  self.client=TestClient(self.api.app)
 def login(self,client=None,username='owner',password='example-test-password'):
  return (client or self.client).post('/api/auth/login',json={'username':username,'password':password})
 def test_anonymous_old_cookie_and_report_routes_blocked(self):
  for path in ['/api/projects','/api/projects/'+self.p['id'],'/api/projects/'+self.p['id']+'/media/frame.png','/api/showcase','/api/evaluation','/api/study','/api/study/media/film.mp4']:
   self.assertEqual(401,self.client.get(path).status_code,path)
  self.assertEqual(303,self.client.get('/?project='+self.p['id'],follow_redirects=False).status_code)
  self.assertEqual(200,self.client.get('/login').status_code)
  self.client.cookies.set('scene_session','x'*64)
  self.assertEqual(401,self.client.get('/api/projects').status_code)
 def test_migration_media_isolation_logout_and_session_persistence(self):
  response=self.login();self.assertEqual(200,response.status_code)
  self.assertIn('HttpOnly',response.headers['set-cookie']);self.assertIn('SameSite=lax',response.headers['set-cookie'])
  self.assertEqual(self.p['id'],self.client.get('/api/projects').json()['projects'][0]['id'])
  self.assertEqual(b'private-media',self.client.get('/api/projects/'+self.p['id']+'/media/frame.png').content)
  token=self.client.cookies.get('scene_auth');self.assertEqual('owner',Accounts(self.store).identity(token)['username'])
  other=TestClient(self.api.app);self.login(other,'other','another-test-password')
  self.assertEqual([],other.get('/api/projects').json()['projects'])
  for suffix in ['', '/media/frame.png']:
   self.assertEqual(404,other.get('/api/projects/'+self.p['id']+suffix).status_code)
  self.assertEqual(404,other.patch('/api/projects/'+self.p['id'],json={'title':'침입'}).status_code)
  for pointer,path in [('showcase.json','/api/showcase/media/frame.png'),('evaluation-project.json','/api/evaluation'),('study-published.json','/api/study')]:
   (Path(self.tmp.name)/pointer).write_text(json.dumps({'project':self.p['id']}))
   self.assertEqual(404,other.get(path).status_code)
  self.client.post('/api/auth/logout');self.client.cookies.set('scene_auth',token)
  self.assertEqual(401,self.client.get('/api/projects').status_code)
  self.assertIsNone(self.accounts.identity(token))
 def test_password_rate_limit_expiration_and_origin(self):
  self.assertEqual(401,self.login(password='wrong').status_code)
  self.assertEqual(403,self.client.post('/api/auth/login',json={'username':'owner','password':'example-test-password'},headers={'Origin':'https://evil.example'}).status_code)
  for _ in range(7):self.login(password='wrong')
  self.assertEqual(429,self.login().status_code)
  self.store.db.execute('DELETE FROM login_failures');self.store.db.commit()
  self.assertEqual(200,self.login().status_code)
  self.store.db.execute('UPDATE account_sessions SET expires=?',(time.time()-1,));self.store.db.commit()
  self.assertEqual(401,self.client.get('/api/projects').status_code)
  row=self.store.db.execute('SELECT password_hash FROM accounts WHERE username=?',('owner',)).fetchone()
  self.assertNotEqual('example-test-password',row[0])

 def test_unrelated_shopping_routes_are_not_published(self):
  self.login()
  for url in ['/shopping/ivs','/api/shopping/channels','/dance']:
   self.assertEqual(404,self.client.get(url).status_code,url)
