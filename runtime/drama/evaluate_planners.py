"""Run manually while the GPU queue is idle; save failures as evaluation data."""
import argparse, json, pathlib, time
from .inference import ALL_MODELS, Inference

def compare_planners(output, progress, save=lambda report: None, suite='baseline'):
    output = pathlib.Path(output); output.mkdir(parents=True, exist_ok=True)
    prompts = [
        '비 오는 밤 마지막 열차를 기다리던 두 첫사랑이 십 년 만에 재회한다.',
        '문 닫은 작은 식당에서 성인 남매가 어머니의 오래된 편지를 발견한다.',
        '정전된 사무실에서 두 동료가 서로 감춰 온 퇴사 계획을 털어놓는다.',
    ]
    models = ['planner','planner38']
    if suite == 'source-fidelity':
        prompts = [
            '등장인물은 흰 가운을 입은 성인 여성 박사 은서와 파란 셔츠를 입은 성인 남성 연구원 도윤이다. 장소는 연구실 한 곳이다. 첫 장면에서 은서가 빨간 봉투를 도윤에게 건넨다. 둘째 장면에서 도윤이 봉투를 열어 파란 열쇠를 꺼낸다. 셋째 장면에서 도윤이 그 열쇠로 작은 금속 상자를 연다. 넷째 장면에서 상자 안이 비어 있는 것을 보고 두 사람이 웃는다. 마지막 대사는 도윤의 "안에 아무것도 없네."다. 인물별 행동, 소품 색깔, 이 네 사건의 순서와 마지막 대사를 그대로 유지해라.',
            '성인 여성 은서, 성인 남성 도윤, 성인 여성 지민 세 사람이 등장한다. 첫 장면은 연구실에서 은서가 도윤에게 빨간 봉투를 건네는 장면이다. 다음 장면은 옥상에서 도윤이 지민에게 그 봉투를 전달하는 장면이다. 마지막 장면은 연구실에서 지민이 은서에게 빈 봉투를 돌려주는 장면이다. 세 사람의 이름, 두 장소, 전달 순서, 총 세 장면을 그대로 유지해라. 새 사건이나 인물을 더하지 마라.',
        ]
        models = ['planner38']
    elif suite != 'baseline': raise ValueError('Unknown planner evaluation suite')
    rows = []; engine = Inference()
    total = len(models)*len(prompts)
    for model in models:
        for index, prompt in enumerate(prompts):
            started = time.time(); row = {'modelKey': model, 'model': ALL_MODELS[model], 'scenario': prompt}
            try:
                plan = engine.plan(prompt, '한국어 단편 드라마', lambda v,m: progress((len(rows)+v)/total, model+' · '+m), model)
                filename = f'{model}-{index}.json'
                (output / filename).write_text(json.dumps(plan, ensure_ascii=False, indent=2))
                row.update(status='generated', plan=filename, generatedPlan=plan, dialogues=[s['dialogue'] for s in plan['scenes']])
            except Exception as e: row.update(status='failed', error=str(e))
            row['seconds'] = round(time.time()-started, 2); rows.append(row)
            (output / 'report.json').write_text(json.dumps({'suite':suite,'cases': rows, 'complete': False}, ensure_ascii=False, indent=2))
            save({'suite':suite,'cases':rows, 'complete':False})
    report = {'suite':suite,'cases': rows, 'complete': True, 'note': '한국어 형식·대사 길이·한 장면 한 화자 검사와 실제 산출물을 함께 검토합니다. 문학적 품질의 자동 점수는 아닙니다.'}
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report

def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--output', required=True)
    args = parser.parse_args()
    compare_planners(args.output, lambda v,m: print(round(v*100),m,flush=True))

if __name__ == '__main__': main()
