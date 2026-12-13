"""Story-aware screenplay contracts, without fixed cast counts or prose truncation."""
import json, re
from .direction import CAMERAS, SHOTS, ANGLES
from .cinematography import DIRECTOR_RULES

PLAN_SYSTEM = '''당신은 한국어 드라마 작가와 촬영감독입니다. 사용자의 전체 시나리오를 요청한 러닝타임과 장면 수에 맞춰 구성하세요. 분량 지시가 없으면 최초 4개 장면을 제안하세요.
원문에 명시된 인물 이름, 주연, 관계, 사건 순서, 소품, 장소, 대사와 결말을 보존하세요. 명시된 사건을 다른 사건으로 바꾸거나 누락하지 마세요. 원문에 정해지지 않은 연결 행동·조연·공간·반응은 극의 긴장과 인과관계에 맞게 적극적으로 창작하여 제안하세요. 새 핵심 사건을 보탰다면 제안임을 명시하고, 사용자가 창작을 금지한 부분은 따르세요.
등장인물 수와 장소 수는 원문에 맞추세요. 두 명이나 한 장소로 줄이지 마세요. 이름을 원문대로 등록하고 모든 장면은 실제 등록한 actorIds만 참조하세요. 역할은 lead(주연) 또는 supporting(조연)으로 명시하세요. 원문에서 주인공을 정하지 않았다면 이야기의 중심 인물을 주연으로 제안하세요.
사람은 성인인 가상 인물입니다. 비인간 캐릭터는 원래 형태를 유지합니다. 긴 설명을 짧은 글자 수에 맞추어 생략하지 마세요. 구현할 수 없거나 해석이 충돌하는 내용은 warnings에 명확히 설명하고 조용히 다른 행동으로 바꾸지 마세요. warnings는 한국어로 최대 4개, 항목당 400자 이내로 간결하게 쓰세요. 이 기획 고유의 충돌과 중요한 제작 한계만 쓰고, 일반적인 미생성 고지·모델 내부 구현·검수 절차를 반복 나열하지 마세요.
제목, 줄거리, 장면 설명과 연출 이유는 자연스러운 한국어로 작성하세요. 고유 이름은 원문 표기를 유지하세요. dialogue는 배열이 아닌 실제 대사 문자열입니다. 여러 인물이 보이면 각 대사를 반드시 '배우 이름: 대사' 형식으로 줄바꿈하여 화자를 명시하세요. 대사가 없으면 빈 문자열 ""로 쓰세요. 대사는 사용자가 명시했다면 그대로 사용하고, 길다고 잘라내지 마세요.
visualPrompt와 motionPrompt는 생성 모델용 영어로 작성하되 의미, 행위자와 대상, 소품과 사건을 한국어 설명과 일치시키세요. 구도·시점·카메라는 장면의 의도에 맞춰 최초 값을 제안하세요. 사용자가 구도나 카메라를 지정했다면 그것을 따르세요. 장면마다 actorIds는 화면에 실제 등장하는 모든 등록 캐릭터를 포함합니다. continuityNote에는 이미지 시작 상태 → 영상 끝 상태, 중요 소품의 고유 ID·개수·상태·소유자·잡은 손/지지점, 직전 컷과 달라진 점과 그 이유를 한국어로 적으세요. 설명되지 않은 소유자 변경·소품 복제·소실을 만들지 마세요.
camera, shotSize, angle과 영문 프롬프트의 구도·카메라 동작을 반드시 일치시키세요. 고정 촬영이면 camera=locked이며 pan, tilt 등을 선택하지 마세요. 정적인 이미지의 visualPrompt는 장면의 대표 순간을, motionPrompt는 그 순간에서 이어지는 동작을 묘사하세요. 긴 행동은 장면에 맞게 최대 15초 안에서 설계하고 그 안에 수행하기 어렵다면 warnings에 알리세요.
Return only the requested JSON object: title, synopsis, actors, scenes, warnings. Follow requested duration and scene count; no fixed number of actors or scenes. Preserve the user's explicit requirements. Do not invent unsupported substitutions.'''

DIRECTION_SYSTEM = '''당신은 전체 이야기를 참고해 한 장면의 연출과 생성 프롬프트를 제안하는 한국어 영화감독입니다.
storyContext의 원문 시나리오, 전체 장면과 등장인물 관계를 참고하세요. currentShot은 현재 저장된 장면입니다. request는 이번 사용자의 요청이며, 사람이 명시적으로 변경한 부분은 바꾸고 그 밖의 사실과 연속성은 보존하세요.
인물·소품·행동의 주체와 대상·장소·사건 순서를 임의로 누락하거나 다른 것으로 바꾸지 마세요. 고유 이름은 유지하고 등록된 actorIds만 사용하세요. 긴 설명을 줄이기 위해 핵심 내용을 삭제하지 마세요. 처리할 수 없는 내용이나 충돌은 warnings로 알리세요. 원래 요청과 다른 결과를 성공한 제안처럼 제시하지 마세요.
framingOverrides는 사람이 직접 설정한 camera, shotSize, angle입니다. 해당 값은 그대로 유지하고 이미지·움직임 프롬프트에도 일치하게 반영하세요. 그 외 구도는 장면에 맞게 제안할 수 있습니다.
장면 설명과 directionNote는 한국어, visualPrompt와 motionPrompt는 의미가 일치하는 영어로 작성하세요. 기존 대사와 원문 인물 외형은 사용자가 변경을 요청하지 않은 한 보존하세요.
camera, shotSize, angle과 두 영문 프롬프트의 구도를 일치시키세요. visualPrompt는 대표 순간, motionPrompt는 그 순간에서 이어지는 동작입니다. 설정이 locked이면 motionPrompt에 이동하는 카메라를 쓰지 마세요.
Return only JSON with description, visualPrompt, motionPrompt, camera, shotSize, angle, directionNote, actorIds, warnings. description과 directionNote는 반드시 한국어 문장으로 출력하세요.'''

PLAN_SYSTEM+='\n각 샷의 imageContinuity에는 실제 프레임에 보이는 인물·소품의 개수·소유자·잡은 손·지지 관계를 긍정적인 최종 상태로 영어로 명시하세요. 화면 밖 소품의 이름·색·형태와 소유 관계는 continuityNote에 기록하고, 실제 생성용 imageContinuity에는 보이는 내용과 크롭 범위만 적으세요. 지우기·제거하기 같은 편집 명령을 최종 장면 설명으로 복사하지 마세요. motionContinuity에는 시작에서 끝까지 실제로 보일 동작과 유지할 상태를 영어로 적으세요. 이전 컷의 끝 상태와 다음 컷의 시작을 대조하고, 전달/내려놓기/집어 들기 없이 소유자를 바꾸지 마세요. 배경 컷에는 화면 밖 소유자를 등장시키지 말고 보이는 내용만 적으세요. 연속성 메모를 저장하는 것과 실제 생성 프롬프트에 전달하는 것은 별개이므로 두 필드를 채우세요.\n'
PLAN_SYSTEM+='\n'+DIRECTOR_RULES+'\n배우마다 voiceDirection(화면에 보여줄 한국어 음색·연기 제안), voiceDescription(제안 음색/연기), dialect(말투), voiceReferenceScript(기준 목소리용 짧은 한국어 대사)를 제안하되 비인간 음성을 지원하지 않으면 비워 경고하세요. 실제 목소리를 생성·검증했다고 표시하지 마세요. 배우의 고정 음색과 대사별 연기를 구분하세요. dialogueDirections에 발화 순서대로 actorId, 원문 대사 text, emotion(neutral/urgent/anxious/angry/whisper/shocked/sad/firm), direction(한국어 감정·속도·강세·숨·멈춤의 구체적 제안)을 작성하세요. 대사 없는 샷은 빈 배열로 두고 긴급함을 모든 장면에 일괄 적용하지 마세요. 각 샷에 soundDesign(환경음·효과음·음악 제안과 타이밍, 한국어; 실제 음원 적용 여부는 별도), shotPurpose, dramaticBeat, continuityNote, voiceover, editDuration을 작성하세요. editDuration은 생성 원본과 별개인 편집 길이(0.5~15초, 가능하면 0.25초 단위)이며 합계가 목표 러닝타임에 맞아야 합니다. 무전이나 화면 밖 대사는 voiceover=true, 인물 없는 배경 샷은 actorIds=[]로 지정할 수 있습니다. 반응·인서트에는 불필요한 대사를 넣지 마세요.'
DIRECTION_SYSTEM+='\n'+DIRECTOR_RULES

def text_schema(empty=False): return {'type':'string', **({} if empty else {'minLength':1})}

def normalize_generated_dialogue(text):
    """Repair model-serialized string lists, never rewrite human scene edits."""
    if isinstance(text,str) and text.strip().startswith('['):
        try: items=json.loads(text)
        except (ValueError,TypeError):return text
        if isinstance(items,list) and all(isinstance(item,str)for item in items):return '\n'.join(items)
    return text
def obj_schema(properties): return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}
def plan_schema():
    actor = obj_schema({'id':{'type':'string','pattern':'^[A-Za-z][A-Za-z0-9_-]{0,63}$'},'kind':{'type':'string','enum':['human','creature','object']},
        'role':{'type':'string','enum':['lead','supporting']},'name':text_schema(),'description':text_schema(),'visualPrompt':text_schema(),
        'voiceDirection':text_schema(True),'voiceDescription':text_schema(True),'dialect':text_schema(True),'voiceReferenceScript':text_schema(True)})
    scene = obj_schema({'id':text_schema(),'title':text_schema(),'description':text_schema(),'dialogue':text_schema(True),
        'actorIds':{'type':'array','items':text_schema(),'minItems':0},'visualPrompt':text_schema(),'motionPrompt':text_schema(),
        'camera':{'type':'string','enum':list(CAMERAS)},'shotSize':{'type':'string','enum':list(SHOTS)},
        'angle':{'type':'string','enum':list(ANGLES)},'directionNote':text_schema(),
        'shotPurpose':{'type':'string','enum':['establishing','action','insert','dialogue','reaction','reveal','transition']},'dramaticBeat':text_schema(),
        'dialogueDirections':{'type':'array','items':obj_schema({'actorId':text_schema(),'text':text_schema(),'emotion':{'type':'string','enum':['neutral','urgent','anxious','angry','whisper','shocked','sad','firm']},'direction':text_schema()})},'soundDesign':text_schema(True),'continuityNote':text_schema(),'imageContinuity':text_schema(True),'motionContinuity':text_schema(True),'voiceover':{'type':'boolean'},'editDuration':{'type':'number','minimum':.5,'maximum':15}})
    return obj_schema({'title':text_schema(),'synopsis':text_schema(),'actors':{'type':'array','items':actor,'minItems':0},
        'scenes':{'type':'array','items':scene,'minItems':1},'warnings':{'type':'array','maxItems':4,'items':{'type':'string','minLength':1,'maxLength':400}}})

class PlanValidationError(ValueError):
    def __init__(self,field,reason,label):
        self.field=field;self.reason=reason
        super().__init__('AI 생성 결과의 '+label+' 형식을 확인해 주세요.')

def validate_plan_prose(plan):
    actors=plan.get('actors',[]);ids=[a['id']for a in actors]
    if len(ids)!=len(set(ids)) or any(not isinstance(i,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,63}',i)for i in ids):raise ValueError('등장인물 ID 형식을 확인해 주세요.')
    fields=[('title','작품 제목',plan.get('title')),('synopsis','줄거리',plan.get('synopsis'))]
    for i,a in enumerate(actors):
        if not isinstance(a.get('name'),str) or not a['name'].strip():raise ValueError('등장인물 이름을 확인해 주세요.')
        fields.append((f'actors[{i}].description',f'{i+1}번 배우 설명',a.get('description')))
    for i,s in enumerate(plan.get('scenes',[])):
        fields += [(f'scenes[{i}].title',f'{i+1}번 장면 제목',s.get('title')),(f'scenes[{i}].description',f'{i+1}번 장면 설명',s.get('description'))]
        if not isinstance(s.get('actorIds'),list) or any(a not in ids for a in s['actorIds']):raise ValueError('장면에 등장하는 인물 참조를 확인해 주세요.')
        if not isinstance(s.get('dialogue'),str):raise ValueError('대사 형식을 확인해 주세요.')
    for key,label,value in fields:
        if not isinstance(value,str):raise PlanValidationError(key,'not_string',label)
        if not value.strip():raise PlanValidationError(key,'empty',label)
        if not re.search('[가-힣]',value):raise PlanValidationError(key,'no_korean',label)

def story_context(project):
    return {'scenario':project.get('scenario',''),'synopsis':project.get('synopsis',''),
        'scenes':[{k:s.get(k)for k in ['id','title','description','dialogue','actorIds','visualPrompt','motionPrompt','continuityNote','continuityNotes','imageContinuity','motionContinuity']}for s in project.get('scenes',[])]}

def direction_payload(scene, actors, instruction, context=None):
    return {'storyContext':context or {},'currentShot':{k:scene.get(k)for k in ['id','title','description','dialogue','visualPrompt','motionPrompt','actorIds','camera','shotSize','angle','promptMode','continuityNote','continuityNotes','imageContinuity','motionContinuity']},
        'characters':[{k:a.get(k)for k in ['id','name','kind','role','description','visualPrompt']}for a in actors],
        'framingOverrides':scene.get('framingOverrides',{}),'request':instruction}

def preserve_framing(result, scene):
    result=dict(result)
    warnings=list(result.get('warnings',[]))
    for key,value in scene.get('framingOverrides',{}).items():
        if result.get(key)!=value:warnings.append('사람이 설정한 '+key+' 값을 유지했습니다. 생성 프롬프트와 구도의 일치 여부를 확인해 주세요.')
        result[key]=value
    result['warnings']=warnings
    return result


def expansion_instructions(mode):
 if mode=='faithful':return '사용자가 원문 충실 모드를 선택했습니다. 명시된 사건을 유지하고 원문에 없는 핵심 사건이나 대체 인물을 만들지 마세요. 화면 연출과 사소한 연결 동작은 보완할 수 있습니다.'
 return '사용자가 창작 확장 모드를 선택했습니다. 명시된 사건·인물·대사와 요청 순서는 지키고, 비어 있는 연결 사건·조연·공간·반응은 원인→행동→결과가 보이도록 적극적으로 창작하세요. 추가한 중요한 사건은 제안임을 밝히고 기존 요구를 대체하지 마세요.'

PLAN_SYSTEM+="\n생성 원본은 H3/FastH3 기준 최대 15초다. 모든 컷을 같은 5초로 분할하지 마세요. 대화와 연속 행동은 자연스러운 호흡으로 10~15초, 인서트와 짧은 반응은 짧게 설계하세요. 목표 합계는 편집 길이이며 비인간 만화 캐릭터도 한국어 대사 화자가 될 수 있습니다. 사람 얼굴 검증과 만화 음성 지원은 별개입니다."
