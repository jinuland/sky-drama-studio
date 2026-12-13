"""Per-line acting is separate from actor identity and the literal spoken script."""
import hashlib,json,re
EMOTIONS=('neutral','urgent','anxious','angry','whisper','shocked','sad','firm')
TAGS={'neutral':'','urgent':'[worried][in a hurry tone]','anxious':'[nervous]','angry':'[angry]','whisper':'[whispering]','shocked':'[shocked]','sad':'[sad]','firm':'[determined]'}

def performance_key(scene):return hashlib.sha256(json.dumps({'version':2,'directions':scene['dialogueDirections']},sort_keys=True,ensure_ascii=False).encode()).hexdigest()if scene.get('dialogueDirections')else''
def for_line(scene,actor_id,text):
    clean=lambda v:re.sub(r'[「」“”\"]','',v).strip()
    return next((x for x in scene.get('dialogueDirections',[])if x.get('actorId')==actor_id and clean(x.get('text',''))==clean(text)),{})
def fish_text(text,performance):
    tags=TAGS.get(performance.get('emotion'),'')
    # Free-form notes can contain quoted dialogue and be spoken/repeated by S2.
    # Preserve them in provenance/editor UI; only controlled tags enter synthesis.
    return tags+text

DELIVERY={
    'neutral':'Restrained neutral delivery.', 'urgent':'Urgent, quick clear delivery with a short breath.',
    'anxious':'Anxious restrained delivery with a brief hesitation.', 'angry':'Low controlled anger, clipped delivery.',
    'whisper':'Quiet whispered delivery.', 'shocked':'A brief stunned pause and subdued surprised delivery.',
    'sad':'Soft subdued sad delivery.', 'firm':'Firm precise delivery with controlled breath.'}

def video_performance(rows,names):
    # Never append arbitrary native-language acting notes to a speech generator.
    return ' '.join(f"{names.get(x['actorId'],x['actorId'])}: {DELIVERY.get(x.get('emotion'),DELIVERY['neutral'])}"for x in rows)
