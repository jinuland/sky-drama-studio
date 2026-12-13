"""Contracts for flexible casts, exact human input and story-aware interpretation."""
import copy, importlib, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image
from fastapi.testclient import TestClient
from runtime.drama.story_contract import plan_schema, validate_plan_prose, story_context, normalize_generated_dialogue
from runtime.drama.prompting import image_prompt, video_prompt
from runtime.drama.inference import LocalInference
from runtime.drama.store import Store

class StoryContracts(unittest.TestCase):
    def test_generated_dialogue_is_spoken_text_not_serialized_array(self):
        self.assertEqual('',normalize_generated_dialogue('[]'))
        self.assertEqual('약속을 지켰네.',normalize_generated_dialogue('["약속을 지켰네."]'))
        self.assertEqual('[긴 침묵]',normalize_generated_dialogue('[긴 침묵]'))
    def test_cast_and_story_prose_remain_uncapped(self):
        schema=plan_schema()
        self.assertNotIn('maxItems',schema['properties']['actors'])
        self.assertNotIn('maxItems',schema['properties']['scenes'])
        def walk(value):
            if isinstance(value,dict):
                self.assertNotIn('maxLength',value)
                for v in value.values():walk(v)
            elif isinstance(value,list):
                for v in value:walk(v)
        # Operational warning metadata is bounded; user story, dialogue and cast prose are not.
        for name,value in schema['properties'].items():
            if name!='warnings':walk(value)
        p={'title':'긴 이야기','synopsis':'연구실 이야기 '*1000,'actors':[{'id':i,'name':name,'description':'성인 연구원 설명 '*300}for i,name in [('e','은서'),('d','도윤'),('j','Jimin')]],'scenes':[{'title':'장면','description':'내용 설명 '*1000,'dialogue':'긴 대사 '*100,'actorIds':['e','d','j']}]}
        validate_plan_prose(p)

    def test_background_shots_and_actor_ids_remain_safe(self):
        p={'title':'풍경','synopsis':'빈 연구실의 풍경','actors':[],'scenes':[{'title':'풍경','description':'빈 연구실의 풍경','dialogue':'','actorIds':[]}]}
        validate_plan_prose(p)
        p['actors']=[{'id':'../bad','name':'위험한 ID','description':'인물 설명'}]
        with self.assertRaises(ValueError):validate_plan_prose(p)

    def test_direct_image_payload_is_verbatim_and_framing_is_explicit(self):
        text='  A scientist holds a red envelope.\nKeep the rooftop at sunset.  '
        s={'visualPrompt':text,'promptMode':'direct','framingMode':'prompt','shotSize':'wide','angle':'side'}
        self.assertEqual(text,image_prompt(s,[])['prompt'])
        self.assertEqual('',image_prompt(s,[])['negativePrompt'])
        s['framingMode']='controls'
        self.assertTrue(image_prompt(s,[])['prompt'].startswith(text+'\n\nUSER FRAMING SETTINGS (take priority'))
        s['framingMode']='prompt'
        pipe=Mock();pipe.return_value.images=[Image.new('RGB',(32,18))]
        engine=LocalInference();engine.load=Mock(return_value=pipe)
        fake_torch=types.SimpleNamespace(Generator=Mock(return_value=Mock()))
        with patch.dict(sys.modules,{'torch':fake_torch}):engine.scene(s,[],[],123,lambda *args:None,'image21')
        self.assertEqual(text,pipe.call_args.kwargs['prompt'])

    def test_video_uses_matching_scene_and_motion_without_demo_specific_content(self):
        s={'visualPrompt':'A baker in a kitchen with a green box.','motionPrompt':'The baker opens the green box.','camera':'locked','shotSize':'wide','angle':'side'}
        for route in ['kandinsky6','minimax_h3','fasth3']:
            prompt=video_prompt(s,route,[])['prompt']
            self.assertIn(s['visualPrompt'],prompt);self.assertIn(s['motionPrompt'],prompt)
            for forbidden in ['laboratory','scientist','blue creature','brown beret']:self.assertNotIn(forbidden,prompt)

class StoryWorkflowApi(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.api=importlib.import_module('runtime.drama.app');s=Store(self.tmp.name);self.addCleanup(s.db.close)
        self.enterContext(patch.object(self.api,'store',s));self.enterContext(patch.object(self.api,'DATA',Path(self.tmp.name)))
        self.enterContext(patch.object(self.api,'backup'))
        self.client=TestClient(self.api.app)
        long_story='성인 연구원 세 명이 빨간 봉투를 전달한다. '*200
        response=self.client.post('/api/projects',json={'scenario':long_story})
        self.assertEqual(201,response.status_code)
        p=response.json();p.update(actors=[{'id':key,'name':name,'kind':'human','description':'성인 연구원','visualPrompt':'Adult researcher'}for key,name in [('a1','은서'),('a2','도윤'),('a3','지민')]],scenes=[{'id':'s1','description':'원래 장면','visualPrompt':'A red envelope','motionPrompt':'Slow movement','actorIds':['a1','a2'],'camera':'push','shotSize':'medium','angle':'side','duration':5},{'id':'s2','description':'옥상에서 지민이 기다린다.','actorIds':['a3'],'dialogue':'다음에 만나.'}])
        s.put(p);self.p=p;self.base='/api/projects/'+p['id'];(Path(self.tmp.name)/'models.ready').touch()

    def test_long_human_prompt_preview_and_participants_preserve_exact_input(self):
        text='  A researcher holding a red envelope.\n'*400
        result=self.client.patch(self.base+'/scenes/s1',json={'visualPrompt':text,'description':'긴 장면 설명 '*500,'motionPrompt':'Slow movement '*400,'actorIds':['a1','a2','a3'],'promptMode':'direct','framingMode':'prompt'})
        self.assertEqual(200,result.status_code,result.text)
        scene=result.json()['scenes'][0];self.assertEqual(text,scene['visualPrompt']);self.assertEqual(3,len(scene['actorIds']))
        self.assertEqual(text,self.client.get(self.base+'/scenes/s1/image-prompt').json()['prompt'])
        self.assertEqual(422,self.client.patch(self.base+'/scenes/s1',json={'actorIds':['unknown']}).status_code)
        self.assertEqual(200,self.client.patch(self.base+'/actors/a3/role',json={'role':'lead'}).status_code)
        self.assertEqual('lead',self.api.store.get(self.p['id'])['actors'][2]['role'])

    def test_ai_interpretation_receives_whole_story_and_preserves_manual_camera(self):
        result=self.client.patch(self.base+'/scenes/s1',json={'camera':'locked','shotSize':'wide'})
        self.assertEqual(200,result.status_code)
        self.assertEqual(202,self.client.post(self.base+'/scenes/s1/direction',json={'instruction':'전체 이야기와 지민의 역할을 참고해 장면을 해석해 줘.'}).status_code)
        job=self.api.store.next();engine=Mock();engine.direct.return_value={'description':'세 연구원이 만난다.','visualPrompt':'Three researchers meet.','motionPrompt':'A gentle movement.','directionNote':'인물 관계를 보여 줍니다.','actorIds':['a1','a2','a3'],'camera':'push','shotSize':'close','angle':'side'}
        with patch.object(self.api,'engine',engine):self.api.run_job(job)
        context=engine.direct.call_args.kwargs['story_context'];self.assertEqual(self.p['scenario'],context['scenario']);self.assertEqual('s2',context['scenes'][1]['id'])
        proposal=self.client.get(self.base).json()['scenes'][0]['directionProposal']
        self.assertEqual('locked',proposal['camera']);self.assertEqual('wide',proposal['shotSize']);self.assertTrue(proposal['warnings'])
        self.assertEqual(200,self.client.post(self.base+'/scenes/s1/direction/apply',json={'proposalId':proposal['id']}).status_code)
        prompt=self.client.get(self.base+'/scenes/s1/video-prompt?route=kandinsky6').json()['prompt']
        self.assertIn('Three researchers meet.',prompt);self.assertIn('Locked-off camera',prompt)

    def test_adding_actor_and_first_portrait_preserves_existing_scene_and_export(self):
        p=self.api.store.get(self.p['id']);p.update(castLocked=True,export={'video':'old-final.mp4'});p['scenes'][0].update(image='old.png',video='old.mp4');self.api.store.put(p)
        response=self.client.post(self.base+'/actors',json={'name':'새 동료','description':'붉은 점퍼를 입은 성인 동료','visualPrompt':'An adult researcher in a red jacket'})
        self.assertEqual(201,response.status_code,response.text);added=response.json()['actors'][-1];self.assertEqual(4,len(response.json()['actors']))
        import io
        data=io.BytesIO();Image.new('RGB',(200,200),'blue').save(data,format='PNG')
        with patch.object(self.api.checker,'embeddings',return_value=[object()]):
            response=self.client.put(self.base+'/actors/'+added['id']+'/portrait',content=data.getvalue(),headers={'Content-Type':'image/png'})
        self.assertEqual(200,response.status_code,response.text);result=response.json()
        self.assertEqual('old.mp4',result['scenes'][0]['video']);self.assertEqual('old-final.mp4',result['export']['video']);self.assertTrue(result['castLocked'])

    def test_episode_draft_saves_requested_runtime_and_aspect_ratio(self):
        p=self.api.store.get(self.p['id']);p.update(scenes=[],episodeContext={'sourceEpisodeId':'original'},castLocked=True);self.api.store.put(p)
        response=self.client.patch(self.base+'/scenario',json={'scenario':'새 동료가 합류하여 연구실을 떠나는 다음 이야기입니다.','targetDuration':120,'aspectRatio':'9:16'})
        self.assertEqual(200,response.status_code,response.text);self.assertEqual(120,response.json()['targetDuration']);self.assertEqual('9:16',response.json()['aspectRatio']);self.assertEqual(3,len(response.json()['actors']))

    def test_professional_revision_copies_cast_and_source_coverage_without_overwriting(self):
        before=copy.deepcopy(self.api.store.get(self.p['id']))
        response=self.client.post(self.base+'/revisions',json={'scenario':before['scenario'],'targetDuration':60,'aspectRatio':'9:16','professionalCoverage':True})
        self.assertEqual(201,response.status_code,response.text);result=response.json()
        self.assertEqual(before['actors'],[{k:v for k,v in a.items()if k!='candidates'}for a in result['actors']]);self.assertEqual([],result['scenes']);self.assertEqual(before['scenes'][0]['visualPrompt'],result['shootingContext']['scenes'][0]['visualPrompt']);self.assertEqual(before,self.api.store.get(before['id']))

    def test_editorial_duration_preserves_generated_clip_and_rejects_cut_off_dialogue(self):
        p=self.api.store.get(self.p['id']);s=p['scenes'][0];s.update(duration=5,video='original.mp4',dubbedVideo='final.mp4',voiceMeta={'duration':2.6});p['export']={'video':'old-master.mp4'};self.api.store.put(p)
        response=self.client.patch(self.base+'/scenes/s1',json={'editDuration':3})
        self.assertEqual(200,response.status_code,response.text);self.assertEqual('original.mp4',response.json()['scenes'][0]['video']);self.assertNotIn('export',response.json())
        self.assertEqual(422,self.client.patch(self.base+'/scenes/s1',json={'editDuration':2}).status_code)
        self.assertEqual(422,self.client.patch(self.base+'/scenes/s1',json={'editDuration':6}).status_code)
