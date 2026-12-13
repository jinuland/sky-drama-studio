"""Official SyncNet evaluation on real outputs, isolated from generation."""
import json, os, pathlib, sys, time
import torch

ROOT = pathlib.Path(__file__).resolve().parents[2]
vendor = ROOT/'vendors/LatentSync'
sys.path.insert(0,str(vendor)); os.chdir(vendor)
from eval.syncnet import SyncNetEval
from eval.syncnet_detect import SyncNetDetector
from eval.eval_sync_conf import syncnet_eval

request = json.loads(pathlib.Path(sys.argv[1]).read_text())
torch.set_num_threads(6)
model = SyncNetEval(device='cuda')
model.loadParameters(str(vendor/'checkpoints/auxiliary/syncnet_v2.model'))
rows = []
for index, case in enumerate(request['cases']):
    started = time.time(); row = dict(case)
    target = pathlib.Path(request['temporary'])/str(index)
    target.mkdir(parents=True,exist_ok=True)
    try:
        detector = SyncNetDetector(device='cuda',detect_results_dir=str(target/'detect'))
        offset, confidence = syncnet_eval(model,detector,case['video'],str(target/'temp'),str(target/'detect'))
        row.update(status='measured',confidence=round(float(confidence),4),offsetFrames25fps=int(offset),offsetSeconds=round(int(offset)/25,3))
    except Exception as error:
        row.update(status='failed',error=str(error)[:500])
    row['seconds']=round(time.time()-started,2);rows.append(row)
report={'cases':rows,'model':{'repo':'ByteDance/LatentSync-1.6','revision':'c42c7e6c8e9c213626389fa7d9a3c444b8536353',
        'file':'auxiliary/syncnet_v2.model','codeRevision':'a229c3948406bc2cf6eaf4873e662e70c6a04746'},
        'note':'공식 평가기의 25fps 변환·얼굴 추적 경로를 사용했습니다. 신뢰도와 추정 오프셋은 참고 지표이며 한국어 음소 정합이나 자연스러움의 보장이 아닙니다.'}
pathlib.Path(request['output']).write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps(report,ensure_ascii=False),flush=True)
