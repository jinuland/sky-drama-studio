"""Use the reviewed vendor CLI for S2/Drama 3, with fixed local checkpoints."""
import argparse, json, os, pathlib, sys, time
os.environ.setdefault('HF_DEACTIVATE_ASYNC_LOAD','1')
os.environ.setdefault('FISH_DRAMA3_CUDA_GRAPH','0')
import soundfile as sf

parser=argparse.ArgumentParser();parser.add_argument('--request',required=True);args=parser.parse_args()
request=json.loads(pathlib.Path(args.request).read_text());started=time.time()
from gpu_lease import acquire
_gpu_lease=acquire()
models=json.loads(pathlib.Path(__file__).with_name('candidates.json').read_text());model=models[request['kind']]
snapshot=pathlib.Path('/opt/dlami/nvme/scene-models')/('models--'+model['repo'].replace('/','--'))/'snapshots'/model['revision']
if not snapshot.is_dir(): raise FileNotFoundError('Pinned Fish checkpoint is not cached')
vendor=pathlib.Path('/opt/scene-studio/vendors/fish-speech');sys.path.insert(0,str(vendor));os.chdir(vendor)
from fish_speech.models.text2semantic.inference import main
# Import from the reviewed local runtime before vendor changes sys.path.
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]))
from runtime.drama.performance import fish_text
spoken_input=fish_text(request['text'],request.get('performance',{}))
main.main(args=['--checkpoint-path',str(snapshot),'--text','<|speaker:0|>'+spoken_input,
                '--prompt-audio',request['reference'],'--prompt-text','<|speaker:0|>'+request['referenceText'],
                '--output',request['output'],'--device','cuda:0','--max-new-tokens','400',
                '--output-dir',request['output']+'-tokens','--seed','4217'],standalone_mode=False)
info=sf.info(request['output'])
if info.frames < info.samplerate*0.3: raise ValueError('Fish returned empty speech')
report={'model':model,'kind':request['kind'],'text':request['text'],'duration':round(info.duration,3),'sampleRate':info.samplerate,'cudaGraph':False,
        'precision':'block-FP8 W8A8 experts / BF16 dense and audio tower' if request['kind']=='fish_drama3' else 'BF16',
        'performance':request.get('performance',{}),'performanceApplied':bool(request.get('performance')),'synthesisText':spoken_input,'seconds':round(time.time()-started,2),'reference':pathlib.Path(request['reference']).name}
pathlib.Path(request['output']+'.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False),flush=True)
