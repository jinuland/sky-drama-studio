import importlib, json, os, tempfile, unittest
from pathlib import Path
from fastapi.testclient import TestClient
from runtime.drama.store import Store

class DramaApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ['SCENE_DATA'] = cls.tmp.name
        cls.module = importlib.import_module('runtime.drama.app')
        cls.module.DATA = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def setUp(self):
        self.module.store = Store(Path(self.tmp.name) / self.id().split('.')[-1])
        self.addCleanup(self.module.store.db.close)
        self.client = TestClient(self.module.app)
        self.p = self.client.post('/api/projects', json={'scenario': '비 오는 밤 마지막 열차에서 첫사랑과 재회한다.'}).json()

    def test_session_isolation_includes_media_and_mutations(self):
        other = TestClient(self.module.app)
        self.assertEqual(404, other.get('/api/projects/' + self.p['id']).status_code)
        self.assertEqual(404, other.post(f'/api/projects/{self.p["id"]}/generate', json={'kind': 'plan'}).status_code)
        self.assertEqual(404, other.get(f'/api/projects/{self.p["id"]}/media/test.png').status_code)

    def test_story_revision_preserves_original_and_can_return_to_draft(self):
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,actors=[{'id':'a1'}],scenes=[{'id':'s1','image':'old.png','video':'old.mp4'}]);self.module.store.put(p)
        path='/api/projects/'+p['id']
        result=self.client.post(path+'/revisions',json={'scenario':'두 연구원이 옥상에서 빨간 봉투를 찾는다.'})
        self.assertEqual(201,result.status_code);revised=result.json()
        self.assertEqual(p['id'],revised['parentProjectId']);self.assertEqual([],revised['scenes']);self.assertFalse(revised['castLocked'])
        self.assertEqual(p,self.module.store.get(p['id']))
        self.assertEqual(200,self.client.patch('/api/projects/'+revised['id']+'/scenario',json={'scenario':'두 연구원이 연구실에서 파란 열쇠를 찾는다.'}).status_code)
        self.assertEqual(409,self.client.patch(path+'/scenario',json={'scenario':'기존 결과를 덮어쓰려는 시나리오 변경'}).status_code)
        self.assertEqual(404,TestClient(self.module.app).post(path+'/revisions',json={'scenario':'다른 계정의 시나리오 수정 시도입니다.'}).status_code)

    def test_project_metadata_preserves_media_and_survives_stale_worker_save(self):
        key=self.p['id'];path='/api/projects/'+key
        original=self.module.store.get(key)
        original.update(scenes=[{'id':'s1','image':'frame.png','video':'clip.mp4'}],export={'video':'film.mp4'})
        self.module.store.put(original)
        self.module.store.enqueue(key,'video')
        response=self.client.patch(path,json={'title':'  새 제목  ','description':'  원작 배우 유지  '})
        self.assertEqual(200,response.status_code)
        saved=response.json()
        self.assertEqual('새 제목',saved['title'])
        self.assertEqual('원작 배우 유지',saved['description'])
        self.assertEqual(original['scenes'],saved['scenes'])
        self.assertEqual(original['export'],saved['export'])
        original['title']='GPU가 덮어쓰려는 제목'
        original['scenes'][0]['voiceAudio']='new.wav'
        self.module.store.put(original)
        saved=self.client.get(path).json()
        self.assertEqual('새 제목',saved['title'])
        self.assertEqual('new.wav',saved['scenes'][0]['voiceAudio'])
        self.assertEqual('원작 배우 유지',saved['description'])
        self.assertEqual(404,TestClient(self.module.app).patch(path,json={'title':'침입'}).status_code)
        self.assertEqual(403,self.client.patch(path,json={'title':'다른 출처'},headers={'Origin':'https://other.example'}).status_code)

    def test_project_metadata_validation_and_complete_library(self):
        path='/api/projects/'+self.p['id']
        for body in [{'title':'   '},{'title':'a'*101},{'title':'정상','description':'a'*501}]:
            self.assertEqual(422,self.client.patch(path,json=body).status_code)
        token=self.client.cookies.get(self.module.COOKIE)
        for i in range(17):self.module.store.create(token,'추가 프로젝트 시나리오 '+str(i),'코미디')
        result=self.client.patch(path,json={'title':'가장 최근 수정'})
        self.assertEqual(200,result.status_code)
        listing=self.client.get('/api/projects').json()['projects']
        self.assertEqual(18,len(listing))
        self.assertEqual(self.p['id'],listing[0]['id'])

    def test_shared_demo_ignores_cookies_for_legacy_projects_media_and_edits(self):
        from unittest.mock import patch
        path='/api/projects/'+self.p['id']
        original_token=self.client.cookies.get(self.module.COOKIE)
        folder=self.module.store.root/self.p['id']
        (folder/'shared.png').write_bytes(b'0123456789')
        with patch.object(self.module,'ACCESS_MODE','shared'),patch.object(self.module,'DATA',self.module.store.root):
            laptop=TestClient(self.module.app)
            other=TestClient(self.module.app);other.cookies.set(self.module.COOKIE,'x'*64)
            for client in [laptop,other]:
                listing=client.get('/api/projects')
                self.assertEqual('shared',listing.json()['accessMode'])
                self.assertIn(self.p['id'],[p['id']for p in listing.json()['projects']])
                self.assertNotIn('set-cookie',listing.headers)
                self.assertEqual(200,client.get(path).status_code)
                media=client.get(path+'/media/shared.png',headers={'Range':'bytes=0-3'})
                self.assertEqual(206,media.status_code)
                self.assertEqual(b'0123',media.content)
            updated=laptop.patch(path,json={'title':'다른 노트북에서 수정','description':'같은 서버 프로젝트'})
            self.assertEqual(200,updated.status_code)
            self.assertEqual('다른 노트북에서 수정',self.client.get(path).json()['title'])
            self.assertEqual(403,laptop.patch(path,json={'title':'test'},headers={'Origin':'https://other.example'}).status_code)
            self.assertEqual(404,laptop.get('/api/projects/missing').status_code)
            created=laptop.post('/api/projects',json={'scenario':'새 기기에서도 함께 만드는 공유 프로젝트입니다.'})
            self.assertEqual(201,created.status_code)
            self.assertEqual(200,other.get('/api/projects/'+created.json()['id']).status_code)
            (self.module.store.root/'models.ready').touch()
            with patch.object(self.module,'queue',return_value={'jobId':'test-queue'}) as queued:
                self.assertEqual(202,laptop.post(path+'/generate',json={'kind':'plan'}).status_code)
                queued.assert_called_once()
        # Shared mode never rewrites legacy owners, so a later login migration retains that evidence.
        self.assertEqual(self.p['id'],self.module.store.get(self.p['id'],original_token)['id'])
        self.assertEqual(404,TestClient(self.module.app).get(path).status_code)

    def test_distinct_scene_requests_are_accepted_while_conflicting_edits_are_blocked(self):
        from unittest.mock import patch
        with patch.object(self.module,'DATA',self.module.store.root):
            (self.module.store.root/'models.ready').touch()
            p=self.module.store.get(self.p['id'])
            p.update(castLocked=True,scenes=[{'id':'s'+str(i),'actorIds':[],'duration':5,'visualPrompt':'A scientist in the lab','motionPrompt':'Slow push','camera':'push'}for i in range(1,5)])
            self.module.store.put(p);base='/api/projects/'+p['id']
            for target in ['s3','s4']:
                response=self.client.post(base+'/generate',json={'kind':'image','sceneId':target})
                self.assertEqual(202,response.status_code,response.text)
            self.assertEqual(409,self.client.post(base+'/generate',json={'kind':'image','sceneId':'s3'}).status_code)
            self.assertEqual(202,self.client.post(base+'/scenes/s2/direction',json={'instruction':'소품을 중심으로 차분한 구도를 제안해줘.'}).status_code)
            self.assertEqual(409,self.client.patch(base+'/scenes/s1',json={'camera':'pull'}).status_code)
            self.assertEqual(409,self.client.post(base+'/generate',json={'kind':'storyboard'}).status_code)
            self.assertEqual(3,len(self.client.get(base).json()['jobs']))

    def test_cross_origin_generation_rejected(self):
        response = self.client.post(f'/api/projects/{self.p["id"]}/generate', json={'kind': 'plan'}, headers={'Origin': 'https://another.example'})
        self.assertEqual(403, response.status_code)

    def test_public_study_serves_only_verified_snapshot_and_curated_media(self):
        import hashlib
        root=Path(self.tmp.name);marker=root/'study-published.json'
        self.addCleanup(lambda:marker.unlink(missing_ok=True))
        folder=root/self.p['id'];folder.mkdir(exist_ok=True)
        snapshot=folder/'study-public-snapshot.json'
        self.addCleanup(lambda:snapshot.unlink(missing_ok=True))
        body=json.dumps({'id':self.p['id'],'actors':[{'portrait':'approved.png'}],'scenes':[]}).encode()
        snapshot.write_bytes(body);(folder/'approved.png').write_bytes(b'approved test asset');(folder/'private.log').write_text('private')
        (folder/'evaluation-private.json').write_text('{}')
        marker.write_text(json.dumps({'ready':True,'project':self.p['id'],'snapshotSHA256':hashlib.sha256(body).hexdigest()}))
        anonymous=TestClient(self.module.app)
        self.assertEqual(200,anonymous.get('/api/study').status_code)
        self.assertEqual(200,anonymous.get('/api/study/media/approved.png').status_code)
        self.assertEqual(404,anonymous.get('/api/study/media/private.log').status_code)
        self.assertEqual(404,anonymous.get('/api/study/media/evaluation-private.json').status_code)
        snapshot.write_text('{}')
        self.assertEqual(404,anonymous.get('/api/study').status_code)

    def test_storyboard_keeps_creature_reference_without_applying_human_face_gate(self):
        from unittest.mock import Mock, patch
        from PIL import Image
        p=self.module.store.get(self.p['id'])
        p.update(actors=[{'id':'a1','name':'박사','kind':'human','visualPrompt':'Scientist'}, {'id':'a2','name':'슬라임','kind':'creature','visualPrompt':'Blue slime'}],scenes=[{'id':'s1','title':'포옹','actorIds':['a1','a2'],'seed':1}])
        self.module.store.put(p)
        image=Image.new('RGB',(160,160),'blue')
        engine=Mock();engine.portrait.return_value=image;engine.scene.return_value=image
        checker=Mock();checker.embeddings.return_value=[[1.,0.]];checker.check.return_value={'status':'matched','actors':[{'actorId':'a1','cosine':.9}]}
        jid=self.module.store.enqueue(p['id'],'storyboard');job=self.module.store.next()
        with patch.object(self.module,'DATA',self.module.store.root),patch.object(self.module,'engine',engine),patch.object(self.module,'checker',checker),patch.object(self.module,'backup'):
            self.module.run_job(job)
        result=self.module.store.get(p['id'])
        self.assertTrue(result['castLocked'])
        self.assertEqual(1,checker.embeddings.call_count)
        self.assertEqual(2,len(engine.scene.call_args.args[2]))
        self.assertEqual({'a1'},set(checker.check.call_args.args[0]))
        check=result['scenes'][0]['imageCheck']
        self.assertEqual('review',check['status'])
        self.assertEqual('a2',check['characterReview'][0]['actorId'])
        self.assertEqual(1,engine.scene.call_count)
        self.assertEqual('done',self.module.store.jobs(p['id'])[-1]['state'])
        self.assertIn('영상 생성 전',self.module.store.jobs(p['id'])[-1]['message'])

    def test_character_candidates_preserve_scenes_until_selected_and_keep_history(self):
        from unittest.mock import Mock,patch
        from PIL import Image
        ready=Path(self.tmp.name)/'models.ready';ready.touch();self.addCleanup(lambda:ready.unlink(missing_ok=True))
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,actors=[{'id':'a1','kind':'human','name':'박사','description':'백발의 과학자','visualPrompt':'A silver-haired scientist','portrait':'original.png','referenceHash':'original'}],scenes=[{'id':'s1','actorIds':['a1'],'image':'scene.png','video':'scene.mp4'}],export={'video':'final.mp4'});self.module.store.put(p)
        path=f'/api/projects/{p["id"]}/actors/a1'
        response=self.client.post(path+'/candidates',json={'description':'온화한 백발 과학자','visualPrompt':'A warm silver-haired adult scientist'})
        self.assertEqual(202,response.status_code)
        job=self.module.store.next();engine=Mock();engine.portrait.return_value=Image.new('RGB',(160,160));checker=Mock();checker.embeddings.return_value=[[1.,0.]]
        with patch.object(self.module,'DATA',self.module.store.root),patch.object(self.module,'engine',engine),patch.object(self.module,'checker',checker),patch.object(self.module,'backup'):
            self.module.run_job(job)
        unchanged=self.module.store.get(p['id']);self.assertEqual('original.png',unchanged['actors'][0]['portrait']);self.assertEqual('scene.png',unchanged['scenes'][0]['image']);self.assertIn('export',unchanged)
        candidates=unchanged['actors'][0]['candidates'];self.assertEqual(2,len(candidates));chosen=candidates[-1]['portrait']
        selected=self.client.post(path+'/select',json={'portrait':chosen}).json()
        self.assertEqual(chosen,selected['actors'][0]['portrait']);self.assertEqual(2,selected['castVersion']);self.assertNotIn('image',selected['scenes'][0]);self.assertNotIn('export',selected)
        self.assertEqual(2,len(selected['actors'][0]['candidates']))
        restored=self.client.post(path+'/select',json={'portrait':'original.png'}).json();self.assertEqual('original.png',restored['actors'][0]['portrait'])
        self.assertEqual(404,self.client.post(path+'/select',json={'portrait':'other-actor.png'}).status_code)
        self.assertEqual(404,TestClient(self.module.app).post(path+'/select',json={'portrait':chosen}).status_code)

    def test_direction_proposal_preserves_media_until_applied_and_rejects_stale(self):
        from unittest.mock import Mock,patch
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,actors=[{'id':'a1'}],scenes=[{'id':'s1','actorIds':['a1'],'image':'old.png','video':'old.mp4','visualPrompt':'A frontal close-up','motionPrompt':'A smile','camera':'push','description':'박사의 미소'},{'id':'s2','image':'keep.png'}]);self.module.store.put(p)
        ready=Path(self.tmp.name)/'models.ready';ready.touch();self.addCleanup(lambda:ready.unlink(missing_ok=True))
        path=f'/api/projects/{p["id"]}/scenes/s1/direction'
        self.assertEqual(202,self.client.post(path,json={'instruction':'로우 앵글에서 사선으로 보여줘'}).status_code)
        job=self.module.store.next();engine=Mock();engine.direct.return_value={'description':'낮은 시점에서 박사를 바라본다.','visualPrompt':'Low-angle three-quarter medium shot','motionPrompt':'A gentle smile','camera':'track','shotSize':'medium','angle':'low','directionNote':'발견의 기쁨을 강조합니다.','actorIds':['a1']}
        with patch.object(self.module,'engine',engine),patch.object(self.module,'backup'):self.module.run_job(job)
        current=self.module.store.get(p['id']);self.assertEqual('old.png',current['scenes'][0]['image']);proposal=current['scenes'][0]['directionProposal']
        # A later camera edit makes the proposal stale; it must not overwrite it.
        self.client.patch(f'/api/projects/{p["id"]}/scenes/s1',json={'camera':'pull'})
        self.assertEqual(409,self.client.post(path+'/apply',json={'proposalId':proposal['id']}).status_code)
        current=self.module.store.get(p['id']);current['scenes'][0]['camera']='push';current['scenes'][0].pop('framingOverrides',None);self.module.store.put(current)
        result=self.client.post(path+'/apply',json={'proposalId':proposal['id']}).json()
        self.assertEqual('low',result['scenes'][0]['angle']);self.assertNotIn('image',result['scenes'][0]);self.assertEqual('keep.png',result['scenes'][1]['image'])
        self.assertEqual('old.png',result['scenes'][0]['directionHistory'][0]['before']['image'])

    def test_public_evaluation_requires_explicit_pointer_and_whitelists_outputs(self):
        other=TestClient(self.module.app)
        pointer=self.module.DATA/'evaluation-project.json'
        self.assertEqual(404,other.get('/api/evaluation').status_code)
        folder=self.module.DATA/self.p['id'];folder.mkdir(exist_ok=True)
        (folder/'portrait.png').write_bytes(b'output')
        (folder/'voice-task-private.json').write_text('{"internal":"request"}')
        (folder/'evaluation-manifest.json').write_text('{"files":[]}')
        p=self.module.store.get(self.p['id']);p['actors']=[{'id':'a1','portrait':'portrait.png'}];self.module.store.put(p)
        pointer.write_text(json.dumps({'project':p['id']}));self.addCleanup(lambda:pointer.unlink(missing_ok=True))
        self.assertEqual(200,other.get('/api/evaluation/media/portrait.png').status_code)
        self.assertEqual(200,other.get('/api/evaluation/media/evaluation-manifest.json').status_code)
        self.assertEqual(404,other.get('/api/evaluation/media/voice-task-private.json').status_code)
        self.assertEqual(404,other.get('/api/projects/'+p['id']).status_code)

    def test_generation_uses_reviewed_default_model_selection(self):
        ready = Path(self.tmp.name)/'models.ready'; ready.touch()
        self.addCleanup(lambda:ready.unlink(missing_ok=True))
        response=self.client.post(f'/api/projects/{self.p["id"]}/generate',json={'kind':'plan'})
        self.assertEqual(202,response.status_code)
        options=self.module.store.jobs(self.p['id'])[-1]['options']
        self.assertEqual(self.module.SELECTION['planner'],options['plannerModel'])
        self.assertEqual(self.module.SELECTION['voice'],options['voiceModel'])

    def test_video_requires_current_cast_image(self):
        ready = Path(self.tmp.name) / 'models.ready'; ready.touch()
        self.addCleanup(lambda: ready.unlink(missing_ok=True))
        p = self.module.store.get(self.p['id']); p.update(castLocked=True, scenes=[{'id': 's1', 'image': 'old.png', 'castVersion': 0}]); self.module.store.put(p)
        response = self.client.post(f'/api/projects/{p["id"]}/generate', json={'kind': 'video', 'sceneId': 's1', 'acceptReview': True})
        self.assertEqual(409, response.status_code)

    def test_motion_edit_invalidates_video_but_preserves_reference_image(self):
        p = self.module.store.get(self.p['id']); p.update(export={'video': 'old.mp4'}, scenes=[{'id': 's1', 'image': 'frame.png', 'video': 'old.mp4', 'videoMeta': {}, 'videoCheck': {'status': 'matched'}, 'motionPrompt': 'A small smile.'}]); self.module.store.put(p)
        response = self.client.patch(f'/api/projects/{p["id"]}/scenes/s1', json={'motionPrompt': 'A subtle blink, with steady camera.'})
        self.assertEqual(200, response.status_code)
        changed = response.json(); self.assertEqual('frame.png', changed['scenes'][0]['image'])
        self.assertNotIn('video', changed['scenes'][0]); self.assertNotIn('export', changed)

    def test_dialogue_edit_preserves_base_video_and_invalidates_dub(self):
        p = self.module.store.get(self.p['id'])
        p.update(export={'video': 'old.mp4'}, scenes=[{'id': 's1', 'actorIds': ['a1'], 'image': 'frame.png', 'video': 'base.mp4', 'dialogue': '안녕.', 'voiceAudio': 'old.wav', 'dubbedVideo': 'old.mp4', 'dubCheck': {'status': 'matched'}}])
        self.module.store.put(p)
        response = self.client.patch(f'/api/projects/{p["id"]}/scenes/s1', json={'dialogue': '오랜만이야.'})
        self.assertEqual(200, response.status_code)
        changed = response.json()
        self.assertEqual('base.mp4', changed['scenes'][0]['video'])
        for field in ['voiceAudio', 'dubbedVideo', 'dubCheck']: self.assertNotIn(field, changed['scenes'][0])
        self.assertNotIn('export', changed)

    def test_native_dialogue_edit_removes_video_containing_old_words(self):
        p=self.module.store.get(self.p['id'])
        p['scenes']=[{'id':'s1','image':'keyframe.png','video':'native.mp4','videoMeta':{'nativeAudio':True},'dubbedVideo':'native.mp4','dialogue':'안녕.'}]
        self.module.store.put(p)
        changed=self.client.patch(f'/api/projects/{p["id"]}/scenes/s1',json={'dialogue':'오랜만이야.'}).json()['scenes'][0]
        self.assertEqual('keyframe.png',changed['image'])
        for field in ['video','videoMeta','dubbedVideo']:self.assertNotIn(field,changed)

    def test_native_route_accepts_current_reference_image(self):
        ready=Path(self.tmp.name)/'models.ready';ready.touch();self.addCleanup(lambda:ready.unlink(missing_ok=True))
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,scenes=[{'id':'s1','actorIds':['a1'],'image':'current.png','castVersion':1,'imageCheck':{'status':'matched'}}]);self.module.store.put(p)
        response=self.client.post(f'/api/projects/{p["id"]}/generate',json={'kind':'video','sceneId':'s1','videoModel':'minimax_h3'})
        self.assertEqual(202,response.status_code)
        self.assertEqual('minimax_h3',self.module.store.jobs(p['id'])[-1]['options']['videoModel'])
        self.assertEqual('voice_clone',self.module.store.jobs(p['id'])[-1]['options']['voiceModel'])

    def test_creature_video_uses_image_route_and_keeps_review_gate(self):
        ready=Path(self.tmp.name)/'models.ready';ready.touch();self.addCleanup(lambda:ready.unlink(missing_ok=True))
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,actors=[{'id':'a2','kind':'creature'}],scenes=[{'id':'s1','actorIds':['a2'],'image':'slime.png','castVersion':1,'imageCheck':{'status':'review'}}]);self.module.store.put(p)
        path=f'/api/projects/{p["id"]}/generate'
        self.assertEqual(409,self.client.post(path,json={'kind':'video','videoModel':'minimax_h3'}).status_code)
        self.assertEqual(409,self.client.post(path,json={'kind':'video','videoModel':'kandinsky6'}).status_code)
        self.assertEqual(202,self.client.post(path,json={'kind':'video','videoModel':'kandinsky6','acceptReview':True}).status_code)

    def test_fast_h3_not_selectable_before_real_trial_and_keeps_creature_review(self):
        ready=Path(self.tmp.name)/'models.ready';ready.touch();self.addCleanup(lambda:ready.unlink(missing_ok=True))
        tested=Path(self.tmp.name)/'fasth3-tested.json';self.addCleanup(lambda:tested.unlink(missing_ok=True))
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,actors=[{'id':'a1','kind':'human'},{'id':'a2','kind':'creature'}],scenes=[{'id':'s1','actorIds':['a1','a2'],'image':'mixed.png','dialogue':'안녕, 만나서 반가워.','castVersion':1,'imageCheck':{'status':'review'}}]);self.module.store.put(p)
        path=f'/api/projects/{p["id"]}/generate'
        self.assertEqual(503,self.client.post(path,json={'kind':'video','videoModel':'fasth3','acceptReview':True}).status_code)
        tested.write_text(json.dumps({'ready':True,'revision':json.loads(Path(self.module.__file__).with_name('fasth3.json').read_text())['revision']}))
        self.assertEqual(409,self.client.post(path,json={'kind':'video','videoModel':'fasth3'}).status_code)
        self.assertEqual(409,self.client.post(path,json={'kind':'video','videoModel':'fasth3','acceptReview':True}).status_code)
        p['scenes'][0]['dialogue']='a1: 안녕, 만나서 반가워.';self.module.store.put(p)
        self.assertEqual(202,self.client.post(path,json={'kind':'video','videoModel':'fasth3','acceptReview':True}).status_code)
        self.assertEqual('fasth3',self.module.store.jobs(p['id'])[-1]['options']['videoModel'])

    def test_favorite_keeps_final_video_but_new_dialogue_invalidates_upscale(self):
        p=self.module.store.get(self.p['id'])
        p.update(export={'video':'final.mp4'},scenes=[{'id':'s1','actorIds':['a1'],'video':'base.mp4', 'dialogue':'안녕.', 'upscaledVideo':'large.mp4','upscaleMeta':{},'upscaleCheck':{}}])
        self.module.store.put(p)
        response=self.client.patch(f'/api/projects/{p["id"]}/scenes/s1',json={'favorite':True})
        self.assertEqual('final.mp4',response.json()['export']['video'])
        response=self.client.patch(f'/api/projects/{p["id"]}/scenes/s1',json={'dialogue':'다시 만났네.'})
        for field in ['upscaledVideo','upscaleMeta','upscaleCheck']:self.assertNotIn(field,response.json()['scenes'][0])

    def test_export_requires_voice_review_even_when_face_checks_pass(self):
        p=self.module.store.get(self.p['id'])
        p['scenes']=[{'id':'s1','video':'base.mp4','dubbedVideo':'dub.mp4','dialogue':'여기 있어.','dubCheck':{'status':'matched'},'voiceCheck':{'status':'review'}}]
        self.module.store.put(p)
        with self.assertRaisesRegex(ValueError,'목소리'):
            self.module.run_job({'project':p['id'],'kind':'export','options':{}})

    def test_export_checks_speech_from_actual_mp4(self):
        p=self.module.store.get(self.p['id'])
        p['scenes']=[{'id':'s1','video':'base.mp4','dubbedVideo':'dub.mp4','dialogue':'여기 있어.','dubCheck':{'status':'matched'},'voiceCheck':{'status':'matched'},'dubVoiceCheck':{'status':'review'}}]
        self.module.store.put(p)
        with self.assertRaisesRegex(ValueError,'목소리'):
            self.module.run_job({'project':p['id'],'kind':'export','options':{}})


    def test_different_actor_candidates_can_queue_without_replacing_cast(self):
        p=self.module.store.get(self.p['id']);p['actors']=[{'id':'a','name':'은서','kind':'human'},{'id':'b','name':'도윤','kind':'human'}];self.module.store.put(p)
        (self.module.DATA/'models.ready').touch()
        base='/api/projects/'+p['id']+'/actors/'
        self.assertEqual(202,self.client.post(base+'a/voice-candidates',json={'description':'차분한 성인 여성 목소리'}).status_code)
        self.assertEqual(202,self.client.post(base+'b/candidates',json={'description':'성인 남성','visualPrompt':'Adult male scientist portrait'}).status_code)
        self.assertEqual(409,self.client.post(base+'a/candidates',json={'description':'성인 여성','visualPrompt':'Adult woman portrait'}).status_code)
        self.assertEqual(p,self.module.store.get(p['id']))

    def test_sound_upload_normalizes_and_detaches_without_removing_clip(self):
        import io,wave
        p=self.module.store.get(self.p['id']);p['scenes']=[{'id':'s1','video':'old.mp4','dialogue':''}];self.module.store.put(p)
        buf=io.BytesIO()
        with wave.open(buf,'wb')as w:w.setparams((1,2,16000,1600,'NONE','not compressed'));w.writeframes(b'\0\0'*1600)
        path='/api/projects/'+p['id']+'/scenes/s1/soundtrack'
        response=self.client.put(path,content=buf.getvalue(),headers={'Content-Type':'audio/wav'})
        self.assertEqual(200,response.status_code,response.text)
        shot=response.json()['scenes'][0];self.assertEqual('old.mp4',shot['video']);self.assertTrue((self.module.DATA/p['id']/shot['soundTrack']).is_file())
        detached=self.client.delete(path).json()['scenes'][0];self.assertNotIn('soundTrack',detached);self.assertEqual('old.mp4',detached['video'])
        self.assertTrue((self.module.DATA/p['id']/shot['soundTrack']).exists())


    def test_native_ambience_preview_and_queue_need_no_speaker(self):
        from unittest.mock import patch
        from runtime.drama.fasth3 import ambience_payload
        p=self.module.store.get(self.p['id']);p.update(castLocked=True,actors=[],scenes=[{'id':'s1','image':'station.png','imageCheck':{'status':'matched'},'castVersion':p['castVersion'],'actorIds':[],'dialogue':'','visualPrompt':'Empty rainy station.','motionPrompt':'Rain falls.','seed':1}]);self.module.store.put(p)
        (self.module.DATA/'models.ready').write_text('ready')
        with patch.object(self.module,'fast_h3_status',return_value={'ready':True}):
            result=self.client.get(f'/api/projects/{p["id"]}/scenes/s1/video-prompt?route=fasth3')
            self.assertEqual(200,result.status_code)
            self.assertEqual(ambience_payload(p,p['scenes'][0],self.module.DATA/p['id'])['prompt'],result.json()['prompt'])
            queued=self.client.post(f'/api/projects/{p["id"]}/generate',json={'kind':'video','sceneId':'s1','videoModel':'auto'})
            self.assertEqual(202,queued.status_code,queued.text)
        options=self.module.store.jobs(p['id'])[0]['options'];self.assertEqual('fasth3',options['sceneRoutes']['s1']);self.assertEqual('native',options['dialogueAudioMode'])

if __name__ == '__main__': unittest.main()
