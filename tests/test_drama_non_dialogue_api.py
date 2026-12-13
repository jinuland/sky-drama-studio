import importlib,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from runtime.drama.store import Store
class NonDialogueApiTests(unittest.TestCase):
 def test_environment_selection_keeps_video_and_preserves_prior_export(self):
  api=importlib.import_module('runtime.drama.app')
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);store=Store(root)
   with patch.object(api,'DATA',root),patch.object(api,'store',store),patch.object(api,'backup'):
    client=TestClient(api.app);p=client.post('/api/projects',json={'scenario':'비 오는 역에서 기다린다.'}).json();key=p['id'];folder=root/key;folder.mkdir(exist_ok=True)
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=s=64x64:r=24:d=1','-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264','-c:a','aac','-t','1',str(folder/'native.mp4')],check=True,capture_output=True)
    p.update(scenes=[{'id':'s1','video':'native.mp4','actorIds':[],'dialogue':'','duration':1,'editDuration':1,'videoMeta':{'nativeAudio':True}}],export={'video':'before.mp4'});store.put(p)
    response=client.patch(f'/api/projects/{key}/scenes/s1',json={'noDialogueSoundProfile':'rain'});self.assertEqual(200,response.status_code,response.text);saved=response.json();c=saved['scenes'][0];self.assertEqual('native.mp4',c['video']);self.assertFalse(c['dubMeta']['sourceNativeAudioIncluded']);self.assertEqual('rain',c['dubMeta']['soundProfile']);self.assertNotIn('export',saved);self.assertEqual('before.mp4',saved['exportHistory'][0]['video'])
    self.assertEqual(422,client.patch(f'/api/projects/{key}/scenes/s1',json={'noDialogueSoundProfile':'unknown'}).status_code)
   store.db.close()
 def test_shot_state_edits_invalidate_the_affected_media_and_preserve_history(self):
  api=importlib.import_module('runtime.drama.app')
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);store=Store(root)
   with patch.object(api,'DATA',root),patch.object(api,'store',store),patch.object(api,'backup'):
    client=TestClient(api.app);p=client.post('/api/projects',json={'scenario':'소품을 들고 대화한다.'}).json();key=p['id']
    for field in ['imageContinuity','motionContinuity']:
     with self.subTest(field=field):
      p['scenes']=[{'id':'s1','actorIds':[],'dialogue':'','image':'old.png','video':'old.mp4','videoMeta':{'nativeAudio':True}}];store.put(p)
      r=client.patch(f'/api/projects/{key}/scenes/s1',json={field:'The same right hand retains the prop.'});self.assertEqual(200,r.status_code,r.text);c=r.json()['scenes'][0];self.assertNotIn('video',c);self.assertEqual('old.mp4',c['takeHistory'][-1]['before']['video']);self.assertEqual(field=='motionContinuity','image'in c)
   store.db.close()
