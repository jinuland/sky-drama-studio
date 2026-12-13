"""Real CPU codec checks for continuation references and scene insertion API."""
import importlib, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from fastapi.testclient import TestClient
from runtime.drama.store import Store
from runtime.drama.continuity import capture_last_frame, stale_continuity

@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg required for actual frame extraction')
class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.api=importlib.import_module('runtime.drama.app')
        store=Store(self.tmp.name);self.addCleanup(store.db.close)
        self.enterContext(patch.object(self.api,'store',store))
        self.enterContext(patch.object(self.api,'DATA',Path(self.tmp.name)))
        self.enterContext(patch.object(self.api,'backup'))
        self.client=TestClient(self.api.app)
        self.p=self.client.post('/api/projects',json={'scenario':'박사와 슬라임이 세상을 함께 만난다.'}).json()
        self.path='/api/projects/'+self.p['id'];self.folder=Path(self.tmp.name)/self.p['id']
        self.p.update(visualStyle='animation3d',castLocked=True,actors=[{'id':'a1','name':'박사'}],
            scenes=[{'id':'s1','title':'탄생','description':'탄생 장면','actorIds':['a1'],'duration':5.,'seed':1,
                     'visualPrompt':'A blue slime with scientist','motionPrompt':'Gentle motion','camera':'push','video':'source.mp4','image':'original.png'}],export={'video':'film.mp4'})
        for n,color in enumerate(['red','blue']):Image.new('RGB',(32,32),color).save(self.folder/f'frame{n}.png')
        subprocess.run(['ffmpeg','-v','error','-y','-framerate','1','-i',str(self.folder/'frame%d.png'),
                        '-c:v','libx264','-pix_fmt','yuv420p',str(self.folder/'source.mp4')],check=True,capture_output=True)
        store.put(self.p)
        (Path(self.tmp.name)/'models.ready').touch()

    def add(self, **overrides):
        return self.client.post(self.path+'/scenes',json={'afterSceneId':'s1','title':'새 만남','description':'슬라임이 손으로 뛰어오른다.',**overrides})

    def test_exact_last_decoded_frame_insertion_and_upstream_change_guard(self):
        original=self.p['scenes'][0].copy()
        response=self.add(continuePrevious=True)
        self.assertEqual(201,response.status_code,response.text)
        p=response.json();self.assertEqual('s2',p['addedSceneId']);self.assertEqual(2,len(p['scenes']))
        self.assertEqual(original,p['scenes'][0]);self.assertNotIn('export',p)
        added=p['scenes'][1];self.assertEqual(['a1'],added['actorIds']);self.assertEqual('animation3d',added['visualStyle'])
        self.assertEqual('source.mp4',added['continuity']['sourceVideo'])
        self.assertEqual('review',added['imageCheck']['status'])
        self.assertFalse(added['continuityStale'])
        raw=subprocess.run(['ffmpeg','-v','error','-i',str(self.folder/'source.mp4'),'-f','rawvideo','-pix_fmt','rgb24','pipe:1'],check=True,capture_output=True).stdout
        self.assertEqual(raw[-32*32*3:],Image.open(self.folder/added['image']).convert('RGB').tobytes())
        stored=self.api.store.get(p['id']);stored['scenes'][0]['video']='changed.mp4';self.api.store.put(stored)
        self.assertTrue(self.client.get(self.path).json()['scenes'][1]['continuityStale'])
        self.assertEqual(409,self.client.post(self.path+'/generate',json={'kind':'video','sceneId':'s2','acceptReview':True}).status_code)
        self.assertEqual(409,self.client.post(self.path+'/generate',json={'kind':'export','acceptReview':True}).status_code)

    def test_independent_insert_unique_ids_and_reconnect_invalidates_only_target(self):
        first=self.add().json();second=self.add().json()
        self.assertEqual(['s1','s3','s2'],[s['id']for s in second['scenes']])
        self.assertNotIn('image',second['scenes'][1]);self.assertNotIn('continuity',second['scenes'][1])
        p=self.api.store.get(self.p['id']);p['scenes'][1].update(video='old.mp4',dubbedVideo='old-dub.mp4',voiceAudio='old.wav',upscaledVideo='old-up.mp4');self.api.store.put(p)
        result=self.client.post(self.path+'/scenes/s3/continue')
        self.assertEqual(200,result.status_code,result.text)
        target=result.json()['scenes'][1]
        for key in ['video','dubbedVideo','voiceAudio','upscaledVideo']:self.assertNotIn(key,target)
        self.assertEqual('source.mp4',result.json()['scenes'][0]['video'])
        self.assertTrue((self.folder/'source.mp4').is_file())
        self.assertEqual(409,self.client.post(self.path+'/scenes/s1/continue').status_code)

    def test_owner_busy_missing_source_and_scene_limit(self):
        other=TestClient(self.api.app)
        self.assertEqual(404,other.post(self.path+'/scenes',json={'afterSceneId':'s1','title':'test','description':'other owner'}).status_code)
        self.assertEqual(404,other.post(self.path+'/scenes/s1/continue').status_code)
        self.assertEqual(404,self.add(afterSceneId='missing').status_code)
        self.assertEqual(422,self.add(title='  ').status_code)
        p=self.api.store.get(self.p['id']);p['scenes'][0].pop('video');self.api.store.put(p)
        self.assertEqual(409,self.add(continuePrevious=True).status_code)
        self.assertEqual(1,len(self.api.store.get(p['id'])['scenes']))
        p['scenes']=[{**p['scenes'][0],'id':'s'+str(i+1)} for i in range(24)];self.api.store.put(p)
        self.assertEqual(201,self.add().status_code)
        self.assertEqual(25,len(self.api.store.get(p['id'])['scenes']))
        self.api.store.enqueue(p['id'],'storyboard')
        self.assertEqual(409,self.add().status_code)

    def test_inserting_between_linked_scenes_requires_reconnecting(self):
        response=self.add(continuePrevious=True)
        self.assertEqual(201,response.status_code)
        response=self.add()
        self.assertEqual(201,response.status_code)
        self.assertEqual(['s1','s3','s2'],[s['id']for s in response.json()['scenes']])
        self.assertTrue(response.json()['scenes'][2]['continuityStale'])

    def test_transitive_staleness_and_cycle_detection(self):
        p={'castVersion':1,'scenes':[{'id':'s1','video':'v1.mp4'}, {'id':'s2','video':'v2.mp4','continuity':{'sourceSceneId':'s1','sourceVideo':'v1.mp4','castVersion':1}}, {'id':'s3','continuity':{'sourceSceneId':'s2','sourceVideo':'v2.mp4','castVersion':1}}]}
        self.assertFalse(stale_continuity(p,p['scenes'][2]))
        p['scenes'][0]['video']='new.mp4';self.assertTrue(stale_continuity(p,p['scenes'][2]))
        p['scenes'][0]['video']='v1.mp4';p['scenes'][0]['continuity']={'sourceSceneId':'s2','sourceVideo':'v2.mp4','castVersion':1}
        self.assertTrue(stale_continuity(p,p['scenes'][2]))
