from typing import get_args

from .context import SourceContext
from .stage_3_schema import NonFunctionalCategory, Stage3Result


def validate_stage_3(context: SourceContext, result: Stage3Result) -> None:
    evidence = []
    for item in (*result.data_processing, *result.quality_and_acceptance, *result.non_functional_requirements):
        if item.basis == "explicit" and not item.evidence:
            raise ValueError("需求明确的项目必须提供可核验的原文依据。")
        evidence.extend(item.evidence)

    checklist = {
        (" ".join(item.check_object.split()).casefold(), " ".join(item.rule.split()).casefold())
        for item in result.quality_and_acceptance
    }
    if len(checklist) != len(result.quality_and_acceptance):
        raise ValueError("质量与验收清单有重复的检查对象和规则，请合并。")

    categories = {item.category for item in result.non_functional_requirements}
    if categories != set(get_args(NonFunctionalCategory)):
        raise ValueError("非功能性分析须覆盖全部规定分类，材料缺失时标为未指定。")
    for item in result.non_functional_requirements:
        if item.basis == "unspecified":
            if item.requirement is not None or item.evidence:
                raise ValueError("未指定的非功能性要求必须使用空值，且不附原文依据。")
        elif item.requirement is None:
            raise ValueError("已提取的非功能性要求、建议和待确认事项必须提供说明。")

    context.validate_evidence(evidence)
