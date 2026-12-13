import copy, importlib, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image
from fastapi.testclient import TestClient
from runtime.drama.store import Store
from runtime.drama.image_candidates import fresh_seeds

class ImageCandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.api=importlib.import_module('runtime.drama.app');self.store=Store(self.tmp.name);self.addCleanup(self.store.db.close)
        self.enterContext(patch.object(self.api,'store',self.store));self.enterContext(patch.object(self.api,'DATA',Path(self.tmp.name)))
        self.enterContext(patch.object(self.api,'backup'))
        self.client=TestClient(self.api.app)
        p=self.client.post('/api/projects',json={'scenario':'연구실에서 두 성인이 빨간 봉투를 주고받는다.'}).json()
        p.update(castLocked=True,scenes=[{'id':'s1','title':'봉투 전달','seed':100,'duration':5,'actorIds':[],
            'visualPrompt':'An adult scientist hands a red envelope to a colleague','motionPrompt':'A gentle hand movement',
            'camera':'push','image':'old.png','video':'old.mp4','dubbedVideo':'old-dub.mp4','voiceAudio':'old.wav'}],export={'video':'old-film.mp4'})
        self.store.put(p);self.p=p;self.base='/api/projects/'+p['id'];(Path(self.tmp.name)/'models.ready').touch()

    def run_candidates(self, engine=None):
        response=self.client.post(self.base+'/generate',json={'kind':'image_candidates','sceneId':'s1','candidateCount':4,'imageModel':'image21'})
        self.assertEqual(202,response.status_code,response.text)
        job=self.store.next()
        engine=engine or Mock();engine.scene.return_value=Image.new('RGB',(32,18),'blue')
        with patch.object(self.api,'engine',engine),patch.object(self.api,'checked',return_value={'status':'matched','actors':[]}):self.api.run_job(job)
        return self.store.get(self.p['id']),engine

    def test_new_seeds_are_unique_and_exclude_current_and_prior_candidates(self):
        s={'seed':10,'imageMeta':{'seed':11},'imageCandidates':[{'seed':12}]}
        with patch('runtime.drama.image_candidates.secrets.randbelow',side_effect=[10,11,12,20,20,21,22,23]):
            self.assertEqual([20,21,22,23],fresh_seeds(s,4))

    def test_generation_preserves_active_media_then_selection_invalidates_only_downstream(self):
        before=copy.deepcopy(self.p['scenes'][0]);p,engine=self.run_candidates()
        self.assertEqual(before,{k:v for k,v in p['scenes'][0].items() if k!='imageCandidates'})
        self.assertEqual(self.p['export'],p['export'])
        records=p['scenes'][0]['imageCandidates'];self.assertEqual(4,len(records))
        self.assertEqual(4,len({c['seed']for c in records}))
        self.assertEqual([c['seed']for c in records],[c.args[3]for c in engine.scene.call_args_list])
        self.assertTrue(all((Path(self.tmp.name)/p['id']/c['image']).is_file()for c in records))
        selected=records[1]
        result=self.client.post(self.base+'/scenes/s1/image-candidates/select',json={'candidateId':selected['id']})
        self.assertEqual(200,result.status_code,result.text)
        scene=result.json()['scenes'][0];self.assertEqual('old.mp4',scene['takeHistory'][-1]['before']['video']);self.assertEqual('old.wav',scene['takeHistory'][-1]['before']['voiceAudio']);self.assertEqual(selected['image'],scene['image']);self.assertEqual(selected['seed'],scene['seed'])
        self.assertEqual(4,len(scene['imageCandidates']))
        for key in ['video','dubbedVideo','voiceAudio']:self.assertNotIn(key,scene)
        self.assertNotIn('export',result.json())
        again,_=self.run_candidates();self.assertEqual(8,len(again['scenes'][0]['imageCandidates']))
        self.assertEqual(8,len({c['seed']for c in again['scenes'][0]['imageCandidates']}))

    def test_selection_rejects_old_settings_and_busy_project(self):
        p,_=self.run_candidates();candidate=p['scenes'][0]['imageCandidates'][0]
        p['scenes'][0]['visualPrompt']='A different shot after the settings were changed';self.store.put(p)
        self.assertFalse(self.client.get(self.base).json()['scenes'][0]['imageCandidates'][0]['selectable'])
        response=self.client.post(self.base+'/scenes/s1/image-candidates/select',json={'candidateId':candidate['id']})
        self.assertEqual(409,response.status_code)
        self.assertEqual('old.png',self.store.get(p['id'])['scenes'][0]['image'])
        self.store.enqueue(p['id'],'image','s2')
        self.assertEqual(409,self.client.post(self.base+'/scenes/s1/image-candidates/select',json={'candidateId':candidate['id']}).status_code)

    def test_batch_failure_preserves_completed_candidates_and_active_media(self):
        engine=Mock();engine.scene.side_effect=[Image.new('RGB',(32,18),'blue'),RuntimeError('test failure')]
        with self.assertRaisesRegex(RuntimeError,'test failure'):self.run_candidates(engine)
        p=self.store.get(self.p['id']);self.assertEqual(1,len(p['scenes'][0]['imageCandidates']))
        self.assertEqual('old.png',p['scenes'][0]['image']);self.assertEqual('old.mp4',p['scenes'][0]['video'])
        self.assertIn('export',p)
