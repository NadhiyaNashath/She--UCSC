"""Second opinion: one call that carries the classifier prompt and the severity rubric.

The prompt is the classifier prompt plus the severity assessor's factor checklist and
rubric, cut from the assessor prompt so the three cannot drift. The assessor's few-shot
examples are not included: they are in the assessor's output format and paraphrase the
development cases.

The model returns the seven factors first, then the classifier's fields. The factors are
checked and dropped; the rest is validated by the production IncidentAnalysisOutput schema.

Two uses:
- the eval's single-agent baseline (run_diagnosis_eval.py --ablation single_agent_rubric);
- an independent check in the incident-analysis job: when it disagrees with the
  classifier and the severity assessor, the report goes to a person instead of the
  pipeline guessing (see IncidentAnalysisJob, verifier).
"""

import json

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.severity_assessor import SEVERITY_ASSESSOR_SYSTEM_PROMPT, SEVERITY_FACTOR_NAMES
from app.modules.reports import provider_tools

PROMPT_VERSION = "single-agent-rubric-v2"
_FIELDS_CLAUSE = ("Output JSON only, with exactly these fields and no others: "
                  "incident_type, severity, confidence, red_flags, missing_details, summary_en. ")


def _between(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    return text[begin:text.index(end, begin)].strip()


def build_prompt(classifier_prompt: str | None = None) -> str:
    """Built from the live classifier prompt unless one is given."""
    base = provider_tools.INCIDENT_ANALYSIS_SYSTEM_PROMPT if classifier_prompt is None else classifier_prompt
    if _FIELDS_CLAUSE not in base:
        raise RuntimeError("The classifier prompt's output clause changed; update second_opinion.py")
    # Factor-first instruction and rubric, verbatim from the assessor prompt.
    factor_first = _between(SEVERITY_ASSESSOR_SYSTEM_PROMPT, "First evaluate every factor", " Every factor must be")
    rubric = _between(SEVERITY_ASSESSOR_SYSTEM_PROMPT, "Severity rubric:", " Return JSON only")
    names = ", ".join(SEVERITY_FACTOR_NAMES)
    checklist = (
        f"Severity factors: {names}. {factor_first} Each factor value is exactly yes, no or unknown; "
        "use unknown when the report does not establish it. "
        f"{rubric} "
    )
    output = (
        "Output JSON only, with exactly these fields in this order and no others: factors, "
        "incident_type, severity, confidence, red_flags, missing_details, summary_en. "
        f"factors is an object with exactly these keys: {names}; each value is yes, no or unknown. "
    )
    version_prefix = f"Prompt version: {provider_tools.INCIDENT_ANALYSIS_SYSTEM_PROMPT_VERSION}. "
    return (f"Prompt version: {PROMPT_VERSION}. "
            + base.replace(version_prefix, "", 1).replace(_FIELDS_CLAUSE, checklist + output))


class SingleAgentRubricOutput:
    """Parses the second opinion's reply into the classifier's output schema."""

    @staticmethod
    def model_validate_json(content: str) -> IncidentAnalysisOutput:
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError("single_agent_output_not_object")
        factors = data.pop("factors", None)
        if (not isinstance(factors, dict) or set(factors) != set(SEVERITY_FACTOR_NAMES)
                or any(value not in ("yes", "no", "unknown") for value in factors.values())):
            raise ValueError("single_agent_factors_invalid")
        return IncidentAnalysisOutput.model_validate_json(json.dumps(data))


class GroqSecondOpinionClassifier(provider_tools.GroqIncidentAnalysisClassifier):
    """The classifier call with the rubric-carrying prompt; same limits, retries and validation."""

    operation = "INCIDENT_SECOND_OPINION"

    def _system_prompt(self) -> str:
        return build_prompt()

    def _parse(self, content: str) -> IncidentAnalysisOutput:
        return SingleAgentRubricOutput.model_validate_json(content)
