"""Independent random image candidates; selection alone changes the active shot."""
import secrets, time, uuid
from .direction import direction_fingerprint, DIRECTION_FIELDS
from .characters import with_character_review
from .prompting import image_prompt

def fresh_seeds(scene, count):
    used = {scene.get('seed'), scene.get('imageMeta',{}).get('seed')}
    used.update(c['seed'] for c in scene.get('imageCandidates',[]) if 'seed' in c)
    result = []
    while len(result) < count:
        seed = secrets.randbelow(2**31)
        if seed not in used: result.append(seed); used.add(seed)
    return result

def generate_candidates(project, scene, folder, engine, actors, refs, human_refs,
                        checked, model_key, model, count, progress, save, backup):
    based_on = direction_fingerprint(project,scene)
    batch = uuid.uuid4().hex[:10]
    for index, seed in enumerate(fresh_seeds(scene,count)):
        started = time.monotonic()
        def update(value,message): progress((index+value)/count, f'후보 {index+1}/{count} · '+message)
        update(0,'새 seed로 장면 이미지를 만듭니다.')
        image = engine.scene(scene,actors,list(refs.values()),seed,update,model_key)
        check = with_character_review(checked(human_refs,image),actors)
        name = f'{scene["id"]}-candidate-{batch}-{index+1}.png'
        image.save(folder/name)
        record = {'id':uuid.uuid4().hex,'image':name,'seed':seed,'basedOn':based_on,
            'batch':batch,'createdAt':time.time(),'imageCheck':check,
            'imageMeta':{'model':model,'castVersion':project['castVersion'],
                'references':{a['id']:a['referenceHash']for a in actors},
                'direction':{k:scene.get(k)for k in DIRECTION_FIELDS},
                'seed':seed,'attempts':1,'promptAudit':image_prompt(scene,actors),'seconds':round(time.monotonic()-started,2)}}
        scene.setdefault('imageCandidates',[]).append(record)
        save(project); backup(project,[name])
    progress(1,'이미지 후보가 준비됐습니다. 직접 비교하고 선택하세요.')
