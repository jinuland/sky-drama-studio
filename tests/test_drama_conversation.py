import copy,tempfile,unittest,wave
from pathlib import Path
from unittest.mock import patch
from runtime.drama.conversation import dialogue_turns,resolve_video_route,conversation_prompt
from runtime.drama.conversation_audio import clone_conversation,audio_cache_valid
from runtime.drama.fasth3 import prepare

class ConversationTests(unittest.TestCase):
 def setUp(self):
  self.actors=[{'id':i,'name':name,'kind':'human','portrait':i+'.png','visualPrompt':'Adult researcher in a blue lab coat.','voiceReference':i+'.wav','voiceReferenceText':'안녕하세요.','voiceVersion':1,'voiceReferenceHash':i}for i,name in [('a','지민'),('b','은서')]]
  self.p={'actors':self.actors};self.s={'id':'s1','actorIds':['a','b'],'dialogue':'지민: 찾았어?\n은서: 여기 있어.','duration':5.2,'image':'scene.png','visualPrompt':'Two adult researchers stand beside a red envelope.','motionPrompt':'Both turn gently toward each other.','seed':1}
 def test_two_visible_one_speaks_and_two_named_turns_are_distinct(self):
  self.assertEqual(['a','b'],[t['actorId']for t in dialogue_turns(self.p,self.s)])
  self.s['dialogue']='은서: 여기 있어.';self.assertEqual('b',dialogue_turns(self.p,self.s)[0]['actorId'])
  self.s['dialogue']='여기 있어.'
  with self.assertRaisesRegex(ValueError,'배우 이름'):dialogue_turns(self.p,self.s)
  self.s['dialogue']='다른 사람: 여기 있어.'
  with self.assertRaises(ValueError):dialogue_turns(self.p,self.s)
 def test_routes_and_reference_order_do_not_drop_listening_actor(self):
  turns=dialogue_turns(self.p,self.s)
  self.assertEqual('fasth3',resolve_video_route(self.p,self.s,'auto',True))
  prompt=conversation_prompt(self.actors,turns)
  self.assertIn('지민, S1',prompt);self.assertIn('은서, S2',prompt)
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d)
   def audio(project,working,turns,folder,progress,model):
    working.update(voiceAudio='combined.wav',voiceMeta={'turns':[dict(t,start=i,duration=1)for i,t in enumerate(turns)]},voiceCheck={'status':'matched'})
    return 'combined.wav',working['voiceMeta']
   with patch('runtime.drama.fasth3.design_voices'),patch('runtime.drama.conversation_audio.clone_conversation',side_effect=audio):
    payload,working,speaker,visible=prepare(self.p,self.s,folder,lambda *a:None,lambda *a:None)
   self.assertEqual([str(folder/'a.png'),str(folder/'b.png'),str(folder/'scene.png')],payload['images'])
   self.assertIn('찾았어?',payload['prompt']);self.assertIn('여기 있어.',payload['prompt'])
   self.assertEqual(2,len(speaker['_dialogueTurns']))
  self.s['dialogue']='';self.assertEqual('fasth3',resolve_video_route(self.p,self.s,'auto',True));self.assertEqual('kandinsky6',resolve_video_route(self.p,self.s,'auto',False))
 def test_audio_composition_uses_separate_actor_references_and_timing(self):
  turns=dialogue_turns(self.p,self.s);calls=[]
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d)
   def invoke(folder,payload,progress):
    calls.append(payload)
    with wave.open(payload['output'],'wb')as out:out.setnchannels(1);out.setsampwidth(2);out.setframerate(48000);out.writeframes(b'\0\0'*48000)
    return {'duration':1.0}
   metrics={'cases':[{'speakerCosine':.95,'normalizedKoreanCER':0,'speakerMargin':.2,'referenceSpeakerCount':2}]*2}
   with patch('runtime.drama.conversation_audio.invoke',side_effect=invoke),patch('runtime.drama.conversation_audio.measure_recordings',return_value=metrics):
    scene=copy.deepcopy(self.s);audio,meta=clone_conversation(self.p,scene,turns,folder,lambda *a:None,'fish_s2')
   self.assertTrue(calls[0]['reference'].endswith('a.wav'));self.assertTrue(calls[1]['reference'].endswith('b.wav'))
   self.assertEqual(['찾았어?','여기 있어.'],[p['text']for p in calls])
   self.assertEqual(1.12,meta['turns'][1]['start'])
   with wave.open(str(folder/audio))as out:self.assertAlmostEqual(5.2,out.getnframes()/out.getframerate(),places=3)
   self.assertEqual('matched',scene['voiceCheck']['status'])
   self.assertTrue(audio_cache_valid(scene,turns,self.actors,folder,'fish_s2'))
   changed=copy.deepcopy(self.actors);changed[1]['voiceVersion']=2
   self.assertFalse(audio_cache_valid(scene,turns,changed,folder,'fish_s2'))

 def test_newly_designed_voice_is_in_returned_speaker(self):
  self.s['dialogue']='지민: 찾았어?'
  for a in self.actors:a.pop('voiceReference')
  def design(project,*args):
   for a in project['actors']:a['voiceReference']=a['id']+'-new.wav'
  def clone(project,working,*args):
   working.update(voiceAudio='voice.wav',voiceMeta={'sourceAudio':'voice.wav','voiceVersion':1},voiceCheck={'status':'matched'})
   return 'voice.wav',working['voiceMeta']
  with tempfile.TemporaryDirectory()as d,patch('runtime.drama.fasth3.design_voices',side_effect=design),patch('runtime.drama.fasth3.clone_dialogue',side_effect=clone):
   _,_,speaker,_=prepare(self.p,self.s,Path(d),lambda *a:None,lambda *a:None)
  self.assertEqual('a-new.wav',speaker['voiceReference'])

 def test_whole_audio_extra_words_cannot_pass_only_turn_checks(self):
  from runtime.drama.conversation_audio import measure_conversation
  rows=[{'speakerCosine':.95,'normalizedKoreanCER':0,'speakerMargin':.2,'referenceSpeakerCount':2}]*2+[{'normalizedKoreanCER':.5,'transcript':'열쇠 찾았어 응 여기 있어 추가 발화'}]
  turns=[{'actorId':'a','text':'열쇠 찾았어?','start':0,'duration':1},{'actorId':'b','text':'응, 여기 있어.','start':1.2,'duration':1}]
  with tempfile.TemporaryDirectory()as d,patch('runtime.drama.conversation_audio.subprocess.run'),patch('runtime.drama.conversation_audio.measure_recordings',return_value={'cases':rows}):
   result=measure_conversation(self.p,self.s,Path(d),'actual.wav',turns,'check')
  self.assertEqual('review',result['status']);self.assertEqual(.5,result['wholeNormalizedKoreanCER'])

 def test_locked_audio_mux_preserves_video_and_replaces_native_voice(self):
  import subprocess,numpy as np
  from runtime.drama.conversation_audio import mux_locked_dialogue
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=24:d=1','-f','lavfi','-i','sine=frequency=300:sample_rate=48000:duration=1','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(folder/'raw.mp4')],check=True)
   subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=700:sample_rate=48000:duration=1',str(folder/'clone.wav')],check=True)
   final,speech,meta=mux_locked_dialogue(folder,'raw.mp4','clone.wav')
   self.assertTrue(meta['videoStreamUnchanged']);self.assertTrue((folder/final).is_file())
   with wave.open(str(folder/speech))as wav:rate=wav.getframerate();samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype=np.int16)
   frequency=np.fft.rfftfreq(len(samples),1/rate)[np.argmax(np.abs(np.fft.rfft(samples)))];self.assertAlmostEqual(700,frequency,delta=10)

class VoiceComparisonCompositionTests(unittest.TestCase):
 def test_single_and_two_turn_composition_terminates_with_finite_exact_duration(self):
  from runtime.drama.quality_voice import concatenate_voice_cases
  with tempfile.TemporaryDirectory()as d:
   folder=Path(d);cases=[]
   for i in range(2):
    name=f'{i}.wav'
    with wave.open(str(folder/name),'wb')as out:
     out.setnchannels(1);out.setsampwidth(2);out.setframerate(24000);out.writeframes(b'\x01\x00'*12000)
    cases.append({'audio':name,'metadata':{'duration':.5}})
   for count,expected in [(1,.5),(2,1.12)]:
    audio=f'combined-{count}.wav';duration=concatenate_voice_cases(folder,cases[:count],audio)
    self.assertAlmostEqual(expected,duration,places=3)
    with wave.open(str(folder/audio))as out:self.assertAlmostEqual(expected,out.getnframes()/out.getframerate(),places=3)
    self.assertLess((folder/audio).stat().st_size,200000)

class OffscreenDialogueTests(unittest.TestCase):
 def test_named_offscreen_voice_is_not_silently_reassigned(self):
  p={'actors':[{'id':'a','name':'지민','kind':'human'},{'id':'b','name':'도윤','kind':'human'}]};scene={'actorIds':['a'],'dialogue':'도윤: 멈춰.'}
  turns=dialogue_turns(p,scene);self.assertEqual('b',turns[0]['actorId'])
  self.assertIn('OFF-SCREEN',conversation_prompt(p['actors'],turns,scene['actorIds']))
