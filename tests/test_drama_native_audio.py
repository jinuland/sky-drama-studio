"""Native joint A/V must never silently replace the generated soundtrack."""
import pathlib,tempfile,unittest
from unittest.mock import patch,Mock
from runtime.drama import fasth3
class NativeAudioTests(unittest.TestCase):
 def test_empty_establishing_shot_does_not_request_partial_face(self):
  scene={'image':'station.png','actorIds':[],'shotSize':'wide','angle':'side','visualPrompt':'Empty station.','seed':1}
  payload=fasth3.ambience_payload({'actors':[]},scene,pathlib.Path('.'),'singularity_v2')
  self.assertNotIn('partial face',payload['prompt']);self.assertIn('Side-on view',payload['prompt']);self.assertEqual(['station.png'],payload['images'])
  self.assertIsNone(payload['audio']);self.assertIn('overall_soundscape:',payload['prompt']);self.assertIn('only these sounds',payload['prompt'])
 def test_silent_person_keeps_identity_without_speaker_tag(self):
  actor={'id':'a','portrait':'a.png'};scene={'image':'scene.png','actorIds':['a'],'shotSize':'medium','angle':'side','seed':1,'ambientSoundPrompt':'Rain on the awning and distant tires on wet pavement'}
  payload=fasth3.ambience_payload({'actors':[actor]},scene,pathlib.Path('.'),'singularity_v2')
  self.assertIn('partial face',payload['prompt']);self.assertIn(scene['ambientSoundPrompt'],payload['prompt']);self.assertNotIn('(S1)',payload['prompt']);self.assertEqual(2,len(payload['images']))
 def test_native_default_keeps_exact_generated_video_and_audio(self):
  working={'voiceAudio':'input.wav','voiceMeta':{'sourceAudio':'source.wav'},'voiceCheck':{'status':'matched'}}
  scene={'id':'s1','dialogue':'안녕','video':'previous.mp4','dubbedVideo':'previous-locked.mp4'};project={'scenes':[scene],'export':{'video':'old.mp4'}};saved=[]
  with tempfile.TemporaryDirectory()as tmp,patch.object(fasth3,'prepare',return_value=({},working,{'voiceReference':'reference.wav'},[])),patch.object(fasth3,'invoke',return_value={'frames':124,'fps':24}),patch.object(fasth3,'verify',return_value=({'contactSheet':'check.jpg'},'native-speech.wav',{'transcript':'안녕'})),patch('runtime.drama.conversation_audio.mux_locked_dialogue',side_effect=AssertionError('Must not replace native audio')):
   files=fasth3.native_scene(project,scene,pathlib.Path(tmp),None,lambda *a:None,saved.append)
  self.assertEqual(scene['video'],scene['dubbedVideo']);self.assertEqual('native-speech.wav',scene['dubVoiceAudio']);self.assertFalse(scene['dubMeta']['postGenerationAudioReplacement']);self.assertEqual('native_unmodified',scene['dubMeta']['audioMode']);self.assertEqual('previous.mp4',scene['videoHistory'][0]['video']);self.assertNotIn('export',project);self.assertIn('input.wav',files);self.assertGreaterEqual(len(saved),1)
 def test_invalid_audio_mode_rejected_before_gpu_work(self):
  with patch.object(fasth3,'prepare')as prepare:
   with self.assertRaises(ValueError):fasth3.native_scene({}, {}, pathlib.Path('.'),None,Mock(),Mock(),audio_mode='unknown')
   prepare.assert_not_called()

 def test_no_dialogue_does_not_design_or_clone_a_voice(self):
  scene={'id':'s1','image':'station.png','actorIds':[],'dialogue':'','visualPrompt':'Empty rainy station.','motionPrompt':'Rain falls.','seed':1,'aspectRatio':'16:9'};project={'actors':[],'scenes':[scene],'castVersion':1};saved=[]
  with tempfile.TemporaryDirectory()as tmp,patch.object(fasth3,'prepare',side_effect=AssertionError('No speaker required')),patch.object(fasth3,'invoke',return_value={'frames':124,'fps':24})as invoke,patch.object(fasth3,'check_dub',return_value={'contactSheet':'check.jpg'}):
   fasth3.native_scene(project,scene,pathlib.Path(tmp),None,lambda *a:None,saved.append)
  self.assertIsNone(invoke.call_args.args[0]['audio']);self.assertEqual(1,len(invoke.call_args.args[0]['images']));self.assertEqual('native_ambience',scene['videoMeta']['audioMode']);self.assertFalse(scene['videoMeta']['conditions']['dialogueTTS'])

 def test_ambience_preview_is_exact_generation_payload(self):
  scene={'id':'s1','image':'station.png','actorIds':[],'dialogue':'','visualPrompt':'Empty station.','motionPrompt':'Rain falls.','seed':1};project={'actors':[],'scenes':[scene],'castVersion':1}
  with tempfile.TemporaryDirectory()as tmp,patch.object(fasth3,'invoke',return_value={'frames':124,'fps':24})as invoke,patch.object(fasth3,'check_dub',return_value={'contactSheet':'check.jpg'}):
   expected=fasth3.ambience_payload(project,scene,pathlib.Path(tmp))
   fasth3.ambience_scene(project,scene,pathlib.Path(tmp),None,lambda *a:None,lambda *a:None)
  self.assertEqual(expected,invoke.call_args.args[0])

 def test_singularity_voice_reference_never_becomes_post_generation_soundtrack(self):
  with patch.object(fasth3,'prepare_singularity')as prepare:
   with self.assertRaisesRegex(ValueError,'원본 음성'):fasth3.native_scene({}, {}, pathlib.Path('.'),None,Mock(),Mock(),audio_mode='locked_clone',model_key='singularity_v2')
   prepare.assert_not_called()
 def test_singularity_prompt_keeps_literal_dialogue_and_is_not_romance_specific(self):
  actor={'id':'a','name':'배우','kind':'human'};scene={'actorIds':['a'],'dialogue':'문 열지 마.','visualPrompt':'A dim spaceship corridor.','motionPrompt':'She backs away from the hatch.'}
  p=fasth3.singularity_prompt(scene,[actor],actor,None,'none');self.assertEqual(1,p.count('문 열지 마.'));self.assertIn('<d>[Korean]',p)
  for wrong in ['umbrella','romance','station','rain outside']:self.assertNotIn(wrong,p)
  self.assertNotIn('<Audio 1>',p)
 def test_singularity_passes_shot_state_to_dialogue_and_silent_routes(self):
  actor={'id':'a','name':'배우','kind':'human','portrait':'a.png'};scene={'image':'scene.png','seed':1,'actorIds':['a'],'dialogue':'안녕.','imageContinuity':'One prop supported by the same right hand.','motionContinuity':'No handoff throughout this shot.'}
  p=fasth3.singularity_prompt(scene,[actor],actor,None,'none');self.assertIn(scene['imageContinuity'],p);self.assertIn(scene['motionContinuity'],p)
  scene['dialogue']='';p=fasth3.ambience_payload({'actors':[actor]},scene,pathlib.Path('.'),'singularity_v2')['prompt'];self.assertIn(scene['imageContinuity'],p);self.assertIn(scene['motionContinuity'],p)
