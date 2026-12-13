"""One bounded, auditable language repair; never weaken the plan validator."""
import copy,re
from .story_contract import PlanValidationError,validate_plan_prose

def validate_or_repair(plan,repair):
    try:
        validate_plan_prose(plan)
        return plan,[]
    except PlanValidationError as error:
        if error.reason!='no_korean':raise
        field=error.field
    fixed=copy.deepcopy(plan)
    match=re.fullmatch(r'(actors|scenes)\[(\d+)\]\.(description|title)',field)
    parent=fixed[match[1]][int(match[2])]if match else fixed
    key=match[3]if match else field
    original=parent[key];replacement=repair(field,original)
    if not isinstance(replacement,str)or not replacement.strip():raise ValueError('한국어 필드 교정 결과가 비어 있습니다.')
    parent[key]=replacement
    validate_plan_prose(fixed)
    return fixed,[{'field':field,'original':original,'replacement':replacement,'method':'same-model single-field language repair'}]
