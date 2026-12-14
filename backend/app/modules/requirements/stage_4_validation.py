from .context import SourceContext
from .stage_4_schema import Stage4Result


def validate_stage_4(context: SourceContext, result: Stage4Result) -> None:
    evidence = [excerpt for risk in result.risks_and_open_questions for excerpt in risk.evidence]
    context.validate_evidence(evidence)
