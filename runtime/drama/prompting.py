"""One image-prompt assembler shared by preview, inference and provenance."""
from .direction import frame_directive
from .shot_state import continuity_prompt

def image_prompt(scene, actors):
    direct=scene.get('promptMode')=='direct'
    source=scene.get('visualPrompt','')
    framing=scene.get('framingMode','controls')
    if direct:
        prompt=source
        negative=scene.get('negativePrompt','')
    else:
        cast=' '.join(f'Image {i+1} is the identity reference for {a["name"]}: {a["visualPrompt"]}.'for i,a in enumerate(actors))
        animated=scene.get('visualStyle')=='animation3d'
        style='Hand-drawn pastel watercolor cartoon, cream paper texture and warm brown outlines. Preserve the supplied character designs.'if scene.get('visualStyle')=='watercolor2d'else'High-end stylized 3D animated feature film. Preserve the supplied character design and distinctive identity.'if animated else'Photorealistic cinematic lighting.'
        prompt=f'{cast} Create ONE cinematic drama film still. Use actor references for identity, not their pose, camera angle or background. Explicit scene action, wardrobe changes and framing take priority over the reference pose and setting. {source}. Preserve the referenced character identities. {style} Coherent anatomy, no text, no watermark, no collage.'
        negative=scene.get('negativePrompt','different identity, different face, duplicate person, distorted face, text, watermark, collage')
    if framing=='controls' and frame_directive(scene):prompt+='\n\nUSER FRAMING SETTINGS (take priority over conflicting composition above): '+frame_directive(scene)
    state=continuity_prompt(scene,'image')
    if state:prompt+='\n\n'+state
    return {'mode':scene.get('promptMode','assisted'),'framingMode':framing,'sourcePrompt':source,
        'prompt':prompt,'negativePrompt':negative,'references':[{'actorId':a['id'],'name':a.get('name'),'portrait':a.get('portrait')}for a in actors]}

def video_prompt(scene, route, actors=None, speaker=None, text=None, turns=None):
    from .direction import CAMERAS
    actors=actors or []
    context=scene.get('visualPrompt','');motion=scene.get('motionPrompt','')
    framing=''
    if scene.get('framingMode','controls')=='controls':
        framing=f'Director framing (take priority over conflicting camera/composition above): {frame_directive(scene)} Camera: {CAMERAS.get(scene.get("camera"),CAMERAS["locked"])}'
    style='Hand-drawn pastel watercolor 2D animation, preserving the supplied original vegetable character designs and warm brown outlines.'if scene.get('visualStyle')=='watercolor2d'else'Stylized 3D animation preserving the supplied character designs.'if scene.get('visualStyle')=='animation3d'else'Cinematic photographic realism.'
    text=scene.get('dialogue','')if text is None else text
    negative='changing identity, duplicate person, deformed face, watermark, subtitles'
    if route in ('video','kandinsky6'):
        prompt=f'Scene context: {context}\nAction and motion: {motion}\nContinuous shot of the same characters and setting as the input image. Follow the specified action without adding unrelated events. Preserve character identities. {style} {framing}'
    elif route=='minimax_h3':
        prompt=(f'subject_definitions: <Subject 1> is the fictional adult actor from <Picture 1>. '
            f'summary: A single continuous Korean drama shot. retention_analysis: Preserve the referenced actor identity and the scene reference. '
            f'detailed_description: {context} {motion} {framing} '
            f'The same actor speaks Korean: "{text}". Match the content, voice and timing of <Audio 1> with natural lip movement. '
            f'overall_soundscape: Clearly audible dialogue matching <Audio 1>, scene-appropriate ambience. No other speakers. non_diegetic_music: None.')
    elif route=='fasth3':
        from .conversation import conversation_prompt
        tags=' '.join(f'<Picture {i+1}> is the identity reference only, not a pose or camera template, for {a["name"]}: {a["visualPrompt"]}.'for i,a in enumerate(actors))
        offscreen=speaker and speaker['id']not in scene.get('actorIds',[])
        prompt=(f'subject_definitions: {tags} <Picture {len(actors)+1}> is the scene reference. '
            f'summary: A single continuous Korean drama shot. retention_analysis: Keep the referenced character identities and distinctive features. '
            f'detailed_description: {context} {motion} {framing} '
            f'The selected character speaks Korean. The ONLY spoken words are: "{text}". '
            f'Preserve the voice and exact words of <Audio 1>. Do not add extra words or spoken labels. '
            + ('The speaker remains off screen; do not add a person.'if offscreen else'Only the selected character speaks with natural lip movement.')
            + ' overall_soundscape: Clearly audible dialogue matching <Audio 1>, scene-appropriate ambience. non_diegetic_music: None.')
        if turns:
            prompt=(f'subject_definitions: {conversation_prompt(actors,turns,scene.get("actorIds",[]),per_turn_audio=scene.get("dialogueReferenceMode")=="per_turn")} <Picture {len(actors)+1}> is the scene composition reference. '
                f'summary: A continuous Korean drama dialogue shot. retention_analysis: Preserve each separately referenced actor identity, hairstyle and clothing throughout. '
                f'detailed_description: {context} {motion} {framing} '
                +('overall_soundscape: Each subject uses only its separately bound Audio reference and exact dialogue. non_diegetic_music: None.'if scene.get('dialogueReferenceMode')=='per_turn'else'overall_soundscape: Exact dialogue and distinct voices from <Audio 1>. non_diegetic_music: None.'))
    if route=='fasth3'and turns:
        from .conversation import h3_reference_dialogue_prompt
        prompt=h3_reference_dialogue_prompt(actors,turns,scene,context,motion,framing,per_turn_audio=scene.get('dialogueReferenceMode')=='per_turn')
    elif route not in ('video','kandinsky6','minimax_h3','fasth3'):raise ValueError('지원하지 않는 영상 경로입니다.')
    if scene.get('voiceover')and route=='fasth3':
        prompt=(f'subject_definitions: {tags} <Picture {len(actors)+1}> is the scene reference. '
            f'detailed_description: {context} {motion} {framing} '
            f'Audio 1 is PRERECORDED RADIO PLAYBACK, not live on-camera speech. It says ONCE: "{text}". '
            'All visible people keep their lips closed throughout and react silently. No visible person speaks. Preserve the supplied faces, clothes and location. No extra words.')
        prompt+=' All words are OFF-SCREEN RADIO playback. All visible actors keep their mouths CLOSED throughout; do not lip-sync visible faces to the radio.'
    if scene.get('dialogueDirections'):
        from .performance import video_performance
        names={a['id']:a.get('name',a['id'])for a in actors}
        prompt+=' Non-spoken acting cues: '+video_performance(scene['dialogueDirections'],names)
    if scene.get('continuity'):prompt+=' Continue the preceding shot from the supplied final-frame reference without resetting the action.'
    state=continuity_prompt(scene,'video')
    if state:prompt+='\n'+state
    if route in ('minimax_h3','fasth3'):prompt=style+' '+prompt
    return {'route':route,'prompt':prompt,'negativePrompt':negative if route in ('video','kandinsky6')else'',
            'dialogueDirections':scene.get('dialogueDirections',[]),'sourceImagePrompt':context,'sourceMotionPrompt':motion,'framingMode':scene.get('framingMode','controls')}
