import pathlib
import tempfile
import unittest
from unittest.mock import patch
from runtime.drama.fasth3 import prepare
from runtime.drama.inference import ALL_MODELS


class SelectedVoiceCacheTests(unittest.TestCase):
    def test_native_video_does_not_reuse_a_different_tts_models_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=pathlib.Path(tmp);(folder/'line.wav').write_bytes(b'existing test asset')
            actor={'id':'a1','kind':'human','name':'박사','portrait':'actor.png','visualPrompt':'An elderly animated scientist',
                   'voiceReference':'ref.wav','voiceReferenceText':'안녕하세요.','voiceReferenceHash':'refhash','voiceVersion':1}
            project={'actors':[actor],'productionVoiceModel':'voice_clone'}
            scene={'id':'s1','actorIds':['a1'],'image':'scene.png','seed':42,'duration':5.175,'dialogue':'안녕하세요.',
                   'visualPrompt':'Laboratory','motionPrompt':'Blink','camera':'locked','voiceAudio':'line.wav','voiceCheck':{'status':'matched'},
                   'voiceMeta':{'model':ALL_MODELS['fish_s2'],'text':'안녕하세요.','alignedDuration':5.175,'referenceHash':'refhash','voiceVersion':1}}
            with patch('runtime.drama.fasth3.design_voices'), patch('runtime.drama.fasth3.clone_dialogue',return_value=('new.wav',{})) as clone:
                prepare(project,scene,folder,lambda *_:None,lambda *_:None)
                self.assertEqual('voice_clone',clone.call_args.args[-1])
            scene['voiceMeta']['model']=ALL_MODELS['voice_clone']
            with patch('runtime.drama.fasth3.design_voices'), patch('runtime.drama.fasth3.clone_dialogue') as clone:
                payload,*_=prepare(project,scene,folder,lambda *_:None,lambda *_:None)
                clone.assert_not_called()
                self.assertEqual(str(folder/'line.wav'),payload['audio'])
