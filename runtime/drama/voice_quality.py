"""Task-specific review gates, calibrated on this fictional cast's pilot speech."""
import math

VOICE_CRITERIA={'minimumSpeakerCosine':.80,'minimumSpeakerMargin':.05,'maximumNormalizedCER':.15}

def voice_quality_check(values):
    keys=['transcript','koreanCER','normalizedKoreanCER','speakerCosine','otherActorCosine','speakerMargin','referenceSpeakerCount']
    result={key:values.get(key)for key in keys}
    if values.get('speakerDuration')is not None:result['speakerWindowSeconds']=values['speakerDuration']
    for key in keys[1:]:
        if isinstance(result[key],(float,int))and not math.isfinite(result[key]):result[key]=None
    try:
        cosine=float(values['speakerCosine']);cer=float(values['normalizedKoreanCER'])
        single=values.get('referenceSpeakerCount')==1
        margin_pass=single or (math.isfinite(float(values['speakerMargin']))and float(values['speakerMargin'])>VOICE_CRITERIA['minimumSpeakerMargin'])
        passed=all(math.isfinite(x)for x in [cosine,cer])and cosine>=VOICE_CRITERIA['minimumSpeakerCosine']and margin_pass and cer<=VOICE_CRITERIA['maximumNormalizedCER']
    except (TypeError,KeyError,ValueError):passed=False
    result.update(status='matched'if passed else 'review',criteria=VOICE_CRITERIA,
                  note='이 가상 배우의 내부 검토 기준입니다. ASR·화자 특징은 청취 품질이나 동일 화자를 보장하지 않습니다.')
    if values.get('referenceSpeakerCount')==1:
        result.update(speakerMargin=None,otherActorCosine=None,otherSpeakerComparison='not_applicable')
        result['note']+=' 사람 화자 기준이 하나여서 다른 화자 대비 차이는 측정하지 않았습니다.'
    return result
