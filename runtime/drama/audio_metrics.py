"""Reproducible Korean transcription and within-cast speaker comparisons.

No speaker score is an identity guarantee or a human naturalness rating.
"""
import argparse, gc, json, pathlib, re, unicodedata, os
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from math import gcd
import torch
from transformers import AutoFeatureExtractor, WavLMForXVector, WhisperProcessor, WhisperForConditionalGeneration
from huggingface_hub.constants import HF_HUB_CACHE
from text_metrics import cer

p = argparse.ArgumentParser(); p.add_argument('--request', required=True);p.add_argument('--device',choices=['cuda','cpu'],default=os.environ.get('SCENE_METRIC_DEVICE','cpu')); a = p.parse_args()
request = json.loads(pathlib.Path(a.request).read_text())
device=a.device
from gpu_lease import acquire
_gpu_lease=acquire() if device=='cuda' else None
models = json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text())
def directory(key):
    m = models[key]; return str(pathlib.Path(HF_HUB_CACHE) / ('models--' + m['repo'].replace('/', '--')) / 'snapshots' / m['revision'])
def audio(path):
    rate, data = wavfile.read(path)
    if np.issubdtype(data.dtype, np.integer): data = data.astype('float32') / np.iinfo(data.dtype).max
    if data.ndim > 1: data = data.mean(axis=1)
    if rate != 16000:
        factor = gcd(rate, 16000); data = resample_poly(data, 16000//factor, rate//factor)
    return np.asarray(data, dtype='float32')

torch.set_num_threads(6)
extractor = AutoFeatureExtractor.from_pretrained(directory('speaker_metric'), local_files_only=True)
model = WavLMForXVector.from_pretrained(directory('speaker_metric'), local_files_only=True).to(device).eval()
def embedding(path,speaker_seconds=None):
    waveform=audio(path)
    if speaker_seconds is not None:waveform=waveform[:max(1,round(float(speaker_seconds)*16000))]
    inputs = extractor(waveform, sampling_rate=16000, return_tensors='pt', padding=True).to(device)
    with torch.inference_mode(): value = model(**inputs).embeddings[0].float().cpu().numpy()
    return value / max(float(np.linalg.norm(value)), 1e-9)
references = {key: embedding(path) for key, path in request['references'].items()}
rows = []
for case in request['cases']:
    value = embedding(case['path'],case.get('speakerDuration')); scores = {key: round(float(value @ ref), 4) for key, ref in references.items()}
    own = scores[case['actorId']]; other = max([s for key, s in scores.items() if key != case['actorId']], default=None)
    rows.append({**case, 'speakerCosine': own, 'otherActorCosine': other, 'speakerMargin': None if other is None else round(own-other, 4), 'referenceSpeakerCount':len(references), 'allSpeakerCosines': scores})
del model, extractor; gc.collect(); torch.cuda.empty_cache()
processor = WhisperProcessor.from_pretrained(directory('asr_metric'), local_files_only=True)
dtype=torch.float16 if device=='cuda'else torch.float32
model = WhisperForConditionalGeneration.from_pretrained(directory('asr_metric'), local_files_only=True, torch_dtype=dtype).to(device).eval()
def transcribe(path):
    values = processor(audio(path), sampling_rate=16000, return_tensors='pt').input_features.to(device, dtype=dtype)
    with torch.inference_mode(): tokens = model.generate(values, language='ko', task='transcribe', max_new_tokens=128)
    return processor.batch_decode(tokens, skip_special_tokens=True)[0]
reference_results={}
for key,path in request['references'].items():
    transcript=transcribe(path); expected=request.get('referenceTexts',{}).get(key)
    reference_results[key]={'file':pathlib.Path(path).name,'transcript':transcript,'expected':expected}
    if expected:reference_results[key].update(koreanCER=cer(expected,transcript),normalizedKoreanCER=cer(expected,transcript,numbers=True))
for row in rows:
    transcript=transcribe(row['path'])
    row.update(transcript=transcript, koreanCER=cer(row['text'], transcript), normalizedKoreanCER=cer(row['text'],transcript,numbers=True))
    row['path'] = pathlib.Path(row['path']).name
report = {'cases': rows, 'references':reference_results,'evaluationDevice':device,'asrPrecision':'FP16'if device=='cuda'else 'FP32', 'speakerMetric': models['speaker_metric'], 'asrMetric': models['asr_metric'], 'note': '한국어 ASR은 전체 파일을 검사합니다. 앱이 추가한 무음 길이를 아는 경우에만 speakerDuration으로 화자 비교 구간을 제한합니다. 원문 CER와 숫자 표기 정규화 CER를 함께 기록하며, 화자 특징은 청취 품질이나 동일성 보장이 아닙니다.'}
pathlib.Path(request['output']).write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False))
