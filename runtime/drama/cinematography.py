"""Shared, versioned film-coverage guidance for the skill and the application."""
import hashlib,pathlib,re
GRAMMAR=pathlib.Path(__file__).with_name('skills')/'short-drama-director/references/film-grammar.md'
FULL_DIRECTOR_RULES=GRAMMAR.read_text()
# Generation gets film craft; technical QA remains in the reusable human/agent skill.
sections=re.split(r'(?=^## )',FULL_DIRECTOR_RULES,flags=re.M)
DIRECTOR_RULES=''.join(section for section in sections if not section.startswith('## 검수'))
DIRECTOR_VERSION=hashlib.sha256(FULL_DIRECTOR_RULES.encode()).hexdigest()
def coverage_review(plan):
 shots=plan.get('scenes',[]);warnings=[]
 if shots and all(s.get('shotSize')in('close','two_shot')and s.get('dialogue')for s in shots):warnings.append('모든 샷이 대사 중심 근접 구도입니다. 공간·행동·단서·반응 커버리지가 필요한지 검토하세요.')
 if shots and all(s.get('camera')=='push'for s in shots):warnings.append('모든 샷이 푸시인입니다. 카메라 움직임의 서사적 이유를 확인하세요.')
 return {'policy':'short-drama-director','version':DIRECTOR_VERSION,'warnings':warnings,'humanReviewRequired':True}
