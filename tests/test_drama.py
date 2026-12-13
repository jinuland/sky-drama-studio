"""Contract tests for actor matching, invalidation and durable queue ownership."""
import pathlib, tempfile, unittest
from runtime.drama.store import Store, invalidate_cast, invalidate_scene, invalidate_voice
from runtime.drama.inference import first_json, validate_plan_language
from runtime.drama.text_metrics import cer
from runtime.drama.identity import assign_faces, FaceChecker
from runtime.drama.voice_quality import voice_quality_check
from runtime.drama.direction import validate_direction

class DramaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(self.tmp.name)
        self.addCleanup(self.store.db.close)
        self.project = self.store.create('owner-token', '비 오는 밤의 재회 이야기입니다.', '로맨스 미스터리')

    def test_other_session_cannot_read_project(self):
        with self.assertRaises(KeyError): self.store.get(self.project['id'], 'other-token')
        self.assertEqual([], self.store.list('other-token'))

    def test_only_one_job_per_project_and_recovery_preserves_queue(self):
        key = self.project['id']; first = self.store.enqueue(key, 'plan')
        with self.assertRaises(ValueError): self.store.enqueue(key, 'storyboard')
        self.assertEqual(first, self.store.next()['id']); self.store.recover()
        self.assertEqual('failed', self.store.jobs(key)[0]['state'])
        self.assertIsNotNone(self.store.enqueue(key, 'plan'))

    def test_scene_jobs_queue_independently_but_same_scene_and_global_jobs_conflict(self):
        key=self.project['id']
        image=self.store.enqueue(key,'image','s3')
        video=self.store.enqueue(key,'video','s4')
        direction=self.store.enqueue(key,'direction','s2')
        for kind,target in [('image','s3'),('direction','s4'),('storyboard',''),('cast',''),('export',''),('voices','')]:
            with self.assertRaises(ValueError):self.store.enqueue(key,kind,target)
        self.assertEqual(image,self.store.next()['id'])
        self.store.job_update(image,'done')
        self.assertEqual(video,self.store.next()['id'])
        self.store.job_update(video,'done')
        self.assertEqual(direction,self.store.next()['id'])
        self.store.job_update(direction,'done')
        self.store.enqueue(key,'export')
        with self.assertRaises(ValueError):self.store.enqueue(key,'image','s1')

    def test_simultaneous_duplicate_submissions_have_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        def request(_):
            try:return self.store.enqueue(self.project['id'],'image','s3')
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(request,range(6)))
        self.assertEqual(1,sum(result is not None for result in results))
        self.assertEqual(1,len(self.store.jobs(self.project['id'])))

    def test_cast_change_invalidates_all_downstream_results(self):
        p = self.project; p.update(castLocked=True, export={'video': 'old.mp4'}, scenes=[{'id': 's1', 'image': 'old.png', 'video': 'old.mp4', 'imageCheck': {'status': 'matched'}, 'videoCheck': {'status': 'matched'}, 'videoMeta': {'inputImage': 'old.png'}}])
        invalidate_cast(p)
        self.assertEqual(2, p['castVersion']); self.assertFalse(p['castLocked'])
        self.assertNotIn('export', p)
        for field in ['image', 'video', 'imageCheck', 'videoCheck', 'videoMeta']: self.assertNotIn(field, p['scenes'][0])

    def test_offscreen_voice_change_invalidates_native_video(self):
        p={'export':{'video':'old.mp4'},'scenes':[{'id':'s1','actorIds':['slime'],'voiceMeta':{'actorId':'doctor'},'image':'scene.png','video':'native.mp4','videoMeta':{'nativeAudio':True},'dubbedVideo':'native.mp4'}]}
        invalidate_voice(p,'doctor')
        self.assertEqual('scene.png',p['scenes'][0]['image'])
        self.assertNotIn('video',p['scenes'][0]);self.assertNotIn('export',p)

    def test_one_face_cannot_pass_for_two_actors(self):
        check = assign_faces({'a1': [1., 0.], 'a2': [1., 0.]}, [[1., 0.]])
        self.assertEqual('review', check['status'])
        self.assertEqual(1, sum(x['status'] == 'matched' for x in check['actors']))

    def test_no_face_does_not_receive_passing_score(self):
        check = assign_faces({'a1': [1., 0.]}, [])
        self.assertEqual('review', check['status']); self.assertIsNone(check['actors'][0]['cosine'])

    def test_borderline_similarity_keeps_precision_below_threshold(self):
        import math
        value=.6197
        check=assign_faces({'a1':[1.,0.]},[[value,math.sqrt(1-value*value)]])
        self.assertEqual('review',check['status'])
        self.assertLess(check['actors'][0]['cosine'],check['threshold'])

    def test_different_voice_does_not_pass_only_by_beating_other_actor(self):
        result=voice_quality_check({'speakerCosine':.4,'speakerMargin':.3,'normalizedKoreanCER':0})
        self.assertEqual('review',result['status'])
        self.assertEqual('matched',voice_quality_check({'speakerCosine':.9,'speakerMargin':.2,'normalizedKoreanCER':0})['status'])
        self.assertEqual('review',voice_quality_check({'speakerCosine':float('nan'),'speakerMargin':.2,'normalizedKoreanCER':0})['status'])

    def test_single_human_voice_does_not_invent_a_comparison_margin(self):
        result=voice_quality_check({'speakerCosine':.9,'speakerMargin':None,'normalizedKoreanCER':0,'referenceSpeakerCount':1})
        self.assertEqual('matched',result['status']);self.assertIsNone(result['speakerMargin']);self.assertIsNone(result['otherActorCosine'])
        self.assertEqual('not_applicable',result['otherSpeakerComparison'])
        self.assertEqual('review',voice_quality_check({'speakerCosine':.9,'speakerMargin':None,'normalizedKoreanCER':0,'referenceSpeakerCount':2})['status'])

    def test_mixed_character_dialogue_clones_the_human_not_the_first_visible_character(self):
        from unittest.mock import patch
        from runtime.drama.audio_pipeline import clone_dialogue
        scene={'id':'s3','actorIds':['a2','a1'],'duration':5.,'dialogue':'a1: 드디어 만났구나.'}
        project={'actors':[{'id':'a2','kind':'creature'},{'id':'a1','kind':'human','voiceReference':'doctor.wav','voiceReferenceText':'안녕하세요.','voiceVersion':1}]}
        metric={'speakerCosine':.9,'speakerMargin':None,'normalizedKoreanCER':0,'referenceSpeakerCount':1}
        with patch('runtime.drama.audio_pipeline.invoke',return_value={'duration':1.2})as invoke,patch('runtime.drama.audio_pipeline.subprocess.run'),patch('runtime.drama.audio_pipeline.measure_recordings',return_value={'cases':[metric]})as measure:
            clone_dialogue(project,scene,pathlib.Path(self.tmp.name),lambda *_:None,'fish_s2')
        self.assertEqual('a1',scene['voiceMeta']['actorId'])
        self.assertTrue(invoke.call_args.args[1]['reference'].endswith('doctor.wav'))
        self.assertEqual('a1',measure.call_args.args[2][0]['actorId'])

    def test_assignment_tracks_identity_not_left_right_position(self):
        check = assign_faces({'a1': [1., 0.], 'a2': [0., 1.]}, [[0., 1.], [1., 0.]])
        self.assertEqual('matched', check['status']); self.assertTrue(all(a['cosine'] == 1.0 for a in check['actors']))

    def test_extra_generated_face_requires_review(self):
        check = assign_faces({'a1': [1., 0.]}, [[1., 0.], [0., 1.]])
        self.assertEqual('review', check['status'])

    def test_sequence_flags_an_extra_face_between_representative_frames(self):
        from unittest.mock import patch
        checker = FaceChecker()
        with patch.object(checker, 'embeddings', side_effect=[[[1.,0.]], [[1.,0.]], [[1.,0.],[0.,1.]], [[1.,0.]]]) as embed:
            result = checker.check_sequence({'a1':object()}, iter([object(),object(),object()]))
        self.assertEqual('review',result['status'])
        self.assertEqual([1],result['reviewFrames'])
        self.assertEqual(3,result['scannedFrames'])
        self.assertEqual(4,embed.call_count)

    def test_voice_change_preserves_picture_but_invalidates_matching_actor_audio(self):
        p = self.project
        p.update(export={'video': 'old.mp4'}, scenes=[{'actorIds': ['a1'], 'image': 'frame.png', 'video': 'base.mp4', 'voiceAudio': 'old.wav', 'dubbedVideo': 'old.mp4'}, {'actorIds': ['a2'], 'dubbedVideo': 'other.mp4'}])
        invalidate_voice(p, 'a1')
        self.assertEqual('frame.png', p['scenes'][0]['image'])
        self.assertEqual('base.mp4', p['scenes'][0]['video'])
        self.assertNotIn('voiceAudio', p['scenes'][0]); self.assertNotIn('dubbedVideo', p['scenes'][0])
        self.assertEqual('other.mp4', p['scenes'][1]['dubbedVideo']); self.assertNotIn('export', p)

    def test_parser_keeps_first_complete_plan_after_repeated_output(self):
        self.assertEqual({'scenes': []}, first_json('```json\n{"scenes":[]}\n```\n{"extra":true}'))

    def test_story_references_can_show_both_scientist_and_slime(self):
        plan={'title':'파랑의 탄생','synopsis':'박사가 슬라임을 안는다.','actors':[{'id':'a1','name':'박사','description':'백발의 과학자'},{'id':'a2','name':'슬라임','description':'파란 생명체'}],'scenes':[{'title':'포옹','description':'박사가 슬라임을 안는다.','dialogue':'드디어 만났구나.','actorIds':['a1','a2']}]}
        validate_plan_language(plan)
        plan['scenes'][0]['actorIds']=['unknown']
        with self.assertRaises(ValueError):validate_plan_language(plan)

    def test_direction_accepts_long_prose_and_rejects_malformed_proposals(self):
        valid={'description':'박사가 슬라임을 안고 미소 짓는다.','visualPrompt':'A three-quarter two shot.','motionPrompt':'Slow lateral tracking.','directionNote':'사선 구도로 유대감을 보여 줍니다.','camera':'track','shotSize':'two_shot','angle':'low','actorIds':['a1','a2']}
        validate_direction(valid,['a1','a2'])
        validate_direction({**valid,'description':'박'*1300},['a1','a2'])
        for changed in [{'description':'English description'},{'':'unwanted field'},{'actorIds':['missing']}]:
            with self.subTest(changed=changed),self.assertRaises(ValueError):validate_direction({**valid,**changed},['a1','a2'])

    def test_lipsync_verifies_actual_model_target_crops_and_preserves_review_status(self):
        import json
        from unittest.mock import Mock
        from PIL import Image
        from runtime.drama.lipsync import check_lipsync_target
        folder=pathlib.Path(self.tmp.name)
        for name in ['target0.png','target1.png']:Image.new('RGB',(160,160),'blue').save(folder/name)
        (folder/'dub.mp4.selection.json').write_text(json.dumps({'faces':['target0.png','target1.png']}))
        checker=Mock()
        def verify(refs,frames):
            self.assertEqual({'a1'},set(refs));self.assertEqual(2,len(list(frames)))
            return {'status':'review','scannedFrames':2,'reviewFrames':[1]}
        checker.check_sequence.side_effect=verify
        result,files=check_lipsync_target('dub.mp4',{'a1':object()},checker,folder)
        self.assertEqual('review',result['status']);self.assertEqual(3,len(files))
        (folder/'dub.mp4.selection.json').write_text('{"faces":[]}')
        with self.assertRaises(ValueError):check_lipsync_target('dub.mp4',{},checker,folder)

    def test_transcription_metric_keeps_number_errors_but_separates_notation(self):
        self.assertGreater(cer('십 년을 기다렸어.','10년을 기다렸어.'),0)
        self.assertEqual(0,cer('십 년을 기다렸어.','10년을 기다렸어.',numbers=True))
        self.assertGreater(cer('십 년을 기다렸어.','7년을 기다렸어.',numbers=True),0)

if __name__ == '__main__': unittest.main()
