"""Character references can include creatures; face scores only apply to humans."""
import re

def candidate_records(actor):
    """Include legacy/current portraits without changing stored data on reads."""
    records = list(actor.get('candidates', []))
    if actor.get('portrait') and not any(c['portrait'] == actor['portrait'] for c in records):
        records.insert(0, {k: actor.get(k) for k in ('portrait', 'portraitModel', 'referenceHash', 'visualPrompt', 'description', 'seed')})
    return records

def is_human(actor):
    if actor.get('kind') in ('human', 'creature', 'object'):
        return actor['kind'] == 'human'
    # Compatibility with plans created before explicit character types existed.
    text = ' '.join(str(actor.get(k, '')) for k in ('name', 'description', 'visualPrompt'))
    return not bool(re.search(r'슬라임|slime creature|non[- ]human|blob[- ]like body', text, re.I))

def with_character_review(check, actors):
    nonhuman = [a for a in actors if not is_human(a)]
    if not nonhuman:
        return check
    return {**check, 'status': 'review', 'characterReview': [
        {'actorId': a['id'], 'status': 'unverified', 'method': 'visual reference review',
         'note': '비인간 캐릭터는 기준 이미지와 외형을 직접 비교해 주세요. 사람 얼굴 점수는 적용하지 않습니다.'}
        for a in nonhuman]}


def can_speak(actor):
    """Speech identity is independent of human face detection."""
    return actor.get('voiceEnabled',True) and actor.get('kind') != 'object'
