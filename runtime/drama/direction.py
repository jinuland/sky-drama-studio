"""Shared shot vocabulary and stale-proposal protection."""
import hashlib, json

CAMERAS = {'locked':'Locked-off camera.', 'push':'Very slow dolly in.', 'pull':'Very slow dolly out revealing the setting.', 'pan':'Gentle horizontal pan.', 'tilt':'Gentle vertical tilt.', 'track':'Slow lateral tracking shot.', 'orbit':'Subtle ten-degree arc around the subject, no full orbit.'}
SHOTS = {'wide':'Wide establishing shot with the environment visible.', 'medium':'Medium shot, waist up.', 'close':'Close-up on the subject.', 'detail':'Insert shot of an important detail.', 'two_shot':'Medium two-shot of the referenced characters together.', 'over_shoulder':'Over-the-shoulder composition with a soft foreground shoulder.'}
ANGLES = {'three_quarter':'Three-quarter view, subject looking into the scene rather than at the camera.', 'side':'Side view with a readable partial face.', 'low':'Subtle low-angle view.', 'high':'Subtle high-angle view.', 'front':'Eye-level frontal view.'}
DIRECTION_FIELDS = ('description','visualPrompt','motionPrompt','camera','shotSize','angle','directionNote','actorIds')

def direction_schema(actor_ids):
    properties={k:{'type':'string','minLength':1}for k in ['description','directionNote','visualPrompt','motionPrompt']}
    properties.update(camera={'type':'string','enum':list(CAMERAS)},shotSize={'type':'string','enum':list(SHOTS)},angle={'type':'string','enum':list(ANGLES)},actorIds={'type':'array','items':({'type':'string','enum':actor_ids}if actor_ids else {'type':'string'}),'minItems':0,'maxItems':len(actor_ids)},warnings={'type':'array','items':{'type':'string'}})
    return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}

def validate_direction(result, actor_ids):
    import re
    if set(result) not in (set(DIRECTION_FIELDS),set(DIRECTION_FIELDS)|{'warnings'}):raise ValueError('연출 제안 필드를 확인해 주세요.')
    for key in ['description','directionNote']:
        if not isinstance(result[key],str) or not result[key].strip() or not re.search('[가-힣]',result[key]):raise ValueError('한국어 연출 설명을 확인해 주세요.')
    for key in ['visualPrompt','motionPrompt']:
        if not isinstance(result[key],str) or not result[key].strip():raise ValueError('연출 프롬프트를 확인해 주세요.')
    if result['camera']not in CAMERAS or result['shotSize']not in SHOTS or result['angle']not in ANGLES:raise ValueError('연출 설정을 확인해 주세요.')
    if not isinstance(result['actorIds'],list) or any(a not in actor_ids for a in result['actorIds']):raise ValueError('연출 제안의 캐릭터 참조를 확인해 주세요.')
    if not isinstance(result.get('warnings',[]),list) or any(not isinstance(w,str)for w in result.get('warnings',[])):raise ValueError('연출 검토 메모 형식을 확인해 주세요.')

def frame_directive(scene):
    shot=SHOTS.get(scene.get('shotSize'))
    angle=ANGLES.get(scene.get('angle'))
    # Empty environments and hand/prop inserts have no visible cast. Camera
    # vocabulary must not invent a face merely to satisfy a saved side angle.
    if scene.get('actorIds') == []:
        angle={'side':'Side-on view of the depicted setting or object.',
               'three_quarter':'Oblique view of the depicted setting or object.'}.get(scene.get('angle'),angle)
        if scene.get('shotSize') == 'medium':shot='Medium framing of the depicted setting or object.'
        if scene.get('shotSize') in ('two_shot','over_shoulder'):shot='Frame only the depicted setting or objects.'
    return ' '.join(x for x in (shot,angle) if x)

def direction_fingerprint(project, scene):
    data = {k:scene.get(k) for k in (*DIRECTION_FIELDS,'dialogue','promptMode','framingMode','negativePrompt','framingOverrides','imageContinuity','motionContinuity')}
    data['castVersion'] = project['castVersion']
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
