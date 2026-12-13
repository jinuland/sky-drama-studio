"""Phased, reproducible drama study executed only by the single-GPU job queue."""
import hashlib
import json
import os
import pathlib
import subprocess
import time
from .inference import ALL_MODELS
from .speed_benchmark import SMALL_VOICE
from .audio_pipeline import invoke, measure_recordings
from .voice_quality import voice_quality_check

ROOT = pathlib.Path(__file__).resolve().parents[2]

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(project, folder, phase, progress, save):
    if phase not in ['casting', 'images', 'voices']:
        raise ValueError('Unknown drama study phase')
    plan = project['studyPlan']
    results = []
    refs = [folder/plan['comicReference']] if phase == 'casting' else [folder/a['portrait'] for a in project['actors']]
    texts = [s['dialogue'] for s in project['scenes']]
    actor = next(a for a in project['actors'] if a.get('voiceReference'))
    specs = [('flux4b', ALL_MODELS['portrait']), ('qwen21', ALL_MODELS['image21'])] if phase != 'voices' else [('qwen06', SMALL_VOICE), ('qwen17', ALL_MODELS['voice_clone']), ('fish_s2', ALL_MODELS['fish_s2'])]
    for index, (key, spec) in enumerate(specs):
        progress(index/len(specs), phase+' · '+key+' · 공통 입력 실제 추론')
        source = {'phase':phase, 'spec':spec, 'referenceHashes':[digest(x) for x in refs],
                  'prompts':plan.get('castingPrompts') if phase=='casting' else plan.get('imagePrompts'),
                  'texts':texts if phase=='voices' else None,
                  'voiceReferenceHash':digest(folder/actor['voiceReference']) if phase=='voices' else None,
                  'seed':4217, 'width':1024,'height':576}
        signature = hashlib.sha256(json.dumps(source,sort_keys=True).encode()).hexdigest()[:12]
        name='study-'+phase+'-'+key+'-'+signature
        final=folder/(name+'-report.json')
        if final.exists():
            report=json.loads(final.read_text())
            if report.get('complete') and all((folder/c.get('image',c.get('audio',''))).is_file() for c in report.get('cases',[])):
                results.append(report)
                continue
        begin=time.perf_counter()
        try:
            if key=='fish_s2':
                cases=[]
                for i,text in enumerate(texts):
                    audio=name+'-'+str(i)+'.wav'
                    meta=invoke(folder,{'kind':'fish_s2','reference':str(folder/actor['voiceReference']),'referenceText':actor['voiceReferenceText'],'text':text,'output':str(folder/audio)},progress)
                    cases.append({'actorId':actor['id'],'audio':audio,'text':text,'duration':meta['duration'],'secondsIncludingLoad':meta['seconds'],'metadata':meta})
                report={'name':name,'kind':'voice','cases':cases}
            else:
                voice=phase=='voices'
                payload={'name':name,'kind':'voice' if voice else 'image','folder':str(folder),'model':spec,
                         'modelKey':'portrait' if key=='flux4b' else 'image21','steps':4 if key=='flux4b' else 40,
                         'references':[str(x) for x in refs], 'prompts':source['prompts'], 'texts':texts,
                         'reference':str(folder/actor['voiceReference']), 'referenceText':actor['voiceReferenceText']}
                task=folder/(name+'-task.json');task.write_text(json.dumps(payload,ensure_ascii=False,indent=2))
                executable=ROOT/('voice-env' if voice else '.venv')/'bin/python'
                env={**os.environ,'HF_HOME':str(ROOT/'data/models')}
                env.pop('PYTORCH_ALLOC_CONF',None);env.pop('PYTORCH_CUDA_ALLOC_CONF',None)
                with (folder/(name+'.log')).open('w') as log:
                    subprocess.run([str(executable),'-m','runtime.drama.speed_worker','--request',str(task)],stdout=log,stderr=subprocess.STDOUT,env=env,check=True,timeout=1800)
                report=json.loads(final.read_text())
            report.update(model=spec,modelKey=key,status='generated',complete=True,inputs=source,
                          processSeconds=round(time.perf_counter()-begin,3),report=final.name)
        except Exception as error:
            report={'name':name,'model':spec,'modelKey':key,'status':'failed','complete':False,'error':str(error)[:700],'inputs':source}
        final.write_text(json.dumps(report,ensure_ascii=False,indent=2));results.append(report)
        project.setdefault('studyResults',{})[phase]={'reports':results,'complete':False};save(project)
    if phase=='voices':
        cases=[c for report in results for c in report.get('cases',[])]
        metrics=measure_recordings(project,folder,cases,'study-voices')
        for row in metrics['cases']:row['qualityCheck']=voice_quality_check(row)
    else:metrics=None
    result={'reports':results,'metrics':metrics,'complete':all(r.get('complete') for r in results),'phase':phase,'report':'study-'+phase+'-report.json'}
    (folder/result['report']).write_text(json.dumps(result,ensure_ascii=False,indent=2))
    project.setdefault('studyResults',{})[phase]=result;save(project)
    return result
