"""Voice candidates never replace the selected voice until the user chooses one."""
import copy
from .audio_pipeline import design_voices
from .store import invalidate_voice
VOICE_FIELDS=['voiceReference','voiceReferenceText','voiceReferenceHash','voiceModel','voiceVersion','voiceMeta','voiceDescription']

def generate_voice_candidate(project,actor,description,folder,progress,save):
 temp=copy.deepcopy(actor)
 for key in VOICE_FIELDS:temp.pop(key,None)
 temp['voiceDescription']=description;mini={'actors':[temp]}
 design_voices(mini,folder,progress,lambda p:None)
 candidate={k:temp[k]for k in VOICE_FIELDS if k in temp}
 actor.setdefault('voiceCandidates',[]).append(candidate);save(project);return candidate['voiceReference']

def select_voice(project,actor,name):
 choices=actor.get('voiceCandidates',[])
 candidate=next((v for v in choices if v.get('voiceReference')==name),None)
 if not candidate:raise ValueError('목소리 후보를 찾을 수 없습니다.')
 old={k:actor[k]for k in VOICE_FIELDS if k in actor}
 if old.get('voiceReference')and not any(v.get('voiceReference')==old['voiceReference']for v in choices):choices.append(old)
 version=actor.get('voiceVersion',0)+1
 actor.update(copy.deepcopy(candidate),voiceVersion=version);invalidate_voice(project,actor['id'])
