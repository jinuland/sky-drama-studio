"""Resolve named dialogue turns without assigning another actor's words silently."""
import re
from .characters import is_human,can_speak

def resolve_video_route(project,scene,requested,fast_ready):
    if requested=='singularity_v2':return 'fasth3'
    if requested!='auto':return requested
    if not str(scene.get('dialogue','')).strip():return 'fasth3'if fast_ready else'kandinsky6'
    dialogue_turns(project,scene)
    if fast_ready:return 'fasth3'
    visible=[a for a in project['actors']if a['id']in scene.get('actorIds',[])]
    if len(visible)==1 and is_human(visible[0]):return 'minimax_h3'
    raise ValueError('배우 참조·대화 생성 경로가 아직 준비되지 않았습니다. 영상만 생성하거나 서버 준비 후 다시 요청해 주세요.')

def reference_actors(project,scene,turns):
    refs=[a for a in project['actors']if a['id']in scene.get('actorIds',[])]
    for turn in turns:
        if not any(a['id']==turn['actorId']for a in refs):refs.append(next(a for a in project['actors']if a['id']==turn['actorId']))
    return refs

def dialogue_turns(project,scene):
    humans=[a for a in project['actors']if can_speak(a)]
    visible=[a for a in humans if a['id']in scene.get('actorIds',[])]
    candidates=visible or humans
    if not candidates:raise ValueError('대사를 할 캐릭터가 없습니다.')
    labels={}
    for a in humans:
        for label in set([a['id'],a.get('name',a['id'])]):labels.setdefault(label,[]).append(a['id'])
    turns=[]
    for line in str(scene.get('dialogue','')).splitlines():
        line=line.strip()
        if not line:continue
        match=re.match(r'^([^:：\n]+)[:：]\s*(.*)$',line)
        if match:
            label,text=match.groups();ids=labels.get(label.strip(),[])
            if len(ids)!=1:raise ValueError('대사의 배우 이름을 확인해 주세요: '+label.strip())
            actor_id=ids[0]
        else:
            if len(candidates)!=1:raise ValueError('두 명 이상이 보이는 장면은 각 줄을 ‘배우 이름: 대사’로 작성해 주세요. 화면에 보이는 인물 수와 발화자는 별도로 처리합니다.')
            actor_id=candidates[0]['id'];text=line
        text=re.sub(r'[「」“”\"]','',text).strip()
        if not text or not re.search('[가-힣]',text):raise ValueError('배우별 한국어 대사를 입력해 주세요.')
        turns.append({'actorId':actor_id,'text':text})
    if not turns:raise ValueError('한국어 대사를 먼저 입력해 주세요.')
    return turns

def conversation_prompt(actors,turns,visible_ids=None,per_turn_audio=False):
    ids=list(dict.fromkeys(t['actorId']for t in turns));names={a['id']:a['name']for a in actors}
    subjects=' '.join(f'<Subject {i+1}> is {a["name"]} from <Picture {i+1}>. Preserve this specific identity throughout all head turns, occlusion and reappearance. Do not exchange identities between people.'for i,a in enumerate(actors))
    if visible_ids is not None:
        subjects+=' '+' '.join(f'<Subject {i+1}> ({a["name"]}) is an OFF-SCREEN voice only. Do not show this person or animate any visible mouth for their lines.'for i,a in enumerate(actors)if a['id']not in visible_ids)
    order=[]
    for turn_index,turn in enumerate(turns):
        subject=next(i+1 for i,a in enumerate(actors)if a['id']==turn['actorId'])
        voice=ids.index(turn['actorId'])+1
        timing=f' Between {turn["start"]:.3f}s and {turn["start"]+turn["duration"]:.3f}s,'if 'start'in turn and 'duration'in turn else''
        binding=f' Voice and exact vocal performance come ONLY from <Audio {turn_index+1}>; copy this recording once.'if per_turn_audio else''
        label=f'Subject {subject}'if per_turn_audio else f'{names[turn["actorId"]]}, S{voice}'
        order.append(f'{timing} <Subject {subject}> ({label}) says ONCE: "{turn["text"]}".{binding} All other subjects listen with closed mouths and do not speak.')
    end=max((t['start']+t['duration']for t in turns if 'start'in t and 'duration'in t),default=None)
    silence=f' After {end:.3f}s through the end, all subjects keep their mouths closed and react silently. Do not repeat any line or move lips as if speaking.'if end is not None else''
    audio_binding=(' '.join(f'[reference generation + audio reuse] <Audio {i+1}>: fully_copy.'for i in range(len(turns)))+' Each Audio belongs only to its explicitly bound subject. ')if per_turn_audio else' Dialogue follows <Audio 1> in this exact alternating order: '
    return subjects+audio_binding+' '.join(order)+(' Preserve each speaker voice from its bound Audio reference. No voice swapping, simultaneous speech or extra words.'if per_turn_audio else' Preserve each speaker\'s distinct voice from their corresponding segment of <Audio 1>. No simultaneous speech, identity swapping or extra words.')+silence

def h3_reference_dialogue_prompt(actors,turns,scene,context,motion,framing,per_turn_audio=True):
    """Full-reference grammar: definitions are not the spoken timeline."""
    ids=list(dict.fromkeys(t['actorId']for t in turns));visible=scene.get('actorIds',[])
    definitions=[];retention=[];timeline=[]
    for i,a in enumerate(actors,1):
        definitions.append(f'<Subject {i}> is {a["name"]} from <Picture {i}>, preserving {a.get("visualPrompt",a.get("description","the supplied character design"))}.')
        retention.append(f'<Subject {i}>: fully_preserved - retain this character identity, colors and accessories; reference portrait pose and background are not transferred.')
    for n,t in enumerate(turns,1):
        subject=next(i+1 for i,a in enumerate(actors)if a['id']==t['actorId']);speaker=ids.index(t['actorId'])+1
        audio=n if per_turn_audio else 1
        if per_turn_audio:
            definitions.append(f'<Audio {audio}> is the voice-timbre and delivery reference for <Subject {subject}> (S{speaker}).')
            retention.append(f'<Audio {audio}>: reference - use only this recording for the timbre and delivery of its bound subject, while performing the specified Korean words. Do not transfer its voice to any other subject.')
        off=' off-screen'if t['actorId']not in visible else''
        segment=(f" in its {t['start']:.3f}-{t['start']+t['duration']:.3f} second input segment"if not per_turn_audio and 'start'in t and 'duration'in t else '')
        timeline.append(f'<Subject {subject}> (S{speaker}){off}, using the distinct voice from <Audio {audio}>{segment}, says ONCE: <d>[Korean] {t["text"]}</d> This speaker then closes their mouth; all other characters listen silently. Finish this line before the next speaker begins.')
    if not per_turn_audio:
        definitions.append('<Audio 1> contains the prerecorded dialogue performances in the same order as the vocal events below. Each segment belongs only to its indicated speaker.')
        retention.append('<Audio 1>: reference - retain the distinct voice and performance of each corresponding input segment, without exchanging voices across characters.')
    definitions.append(f'<Picture {len(actors)+1}> is the composition and background reference for [Shot 1].')
    return ('subject_definitions:\n'+'\n'.join(definitions)+'\nsummary:\n[reference generation + audio reference] A single continuous dialogue scene with individually bound character voices.\nretention_analysis:\n'+'\n'.join(retention)+'\ndetailed_description:\n[Shot 1] '+context+' '+motion+' '+framing+' The following vocal events occur in order within this same shot: '+' '.join(timeline)+' After the final line all characters react silently with closed mouths through the end; no extra words or narration.\noverall_soundscape:\nQuiet scene-appropriate ambience and small physical movement sounds below the dialogue.\nnon_diegetic_music:\nNone.')
