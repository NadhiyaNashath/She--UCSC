"""Measure labeled legal-source retrieval cases using the production lookup."""

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.agents.incident_analysis.tool_framework import AnalysisToolContext
from app.modules.legal_info.repository import LegalInfoRepository
from app.modules.legal_info.schemas import (
    LegalIncidentType,
    LegalInfoArgs,
    LegalLanguage,
    LegalRedFlag,
    LegalSubject,
)
from app.modules.legal_info.service import LegalInfoLookup


class LegalEvalCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    case_id: str = Field(min_length=1, max_length=80)
    incident_type: LegalIncidentType
    red_flags: list[LegalRedFlag] = Field(max_length=7)
    subject: LegalSubject
    language: LegalLanguage
    expected_source_ids: list[str] = Field(max_length=20)

    @field_validator("expected_source_ids")
    @classmethod
    def valid_expected_ids(cls, values: list[str]) -> list[str]:
        try:
            normalized = [str(UUID(value)) for value in values]
        except (TypeError, ValueError):
            raise ValueError("legal_eval_source_id_invalid") from None
        if len(set(normalized)) != len(normalized):
            raise ValueError("legal_eval_source_id_duplicate")
        return normalized


def load_cases(path: Path) -> list[LegalEvalCase]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != {"cases"}:
            raise ValueError
        cases = [LegalEvalCase.model_validate(item) for item in payload["cases"]]
        combinations = [(item.incident_type, item.language) for item in cases]
        expected = {
            (incident_type, language)
            for incident_type in LegalIncidentType.__args__
            for language in ("en", "si", "ta")
        }
        if len(combinations) != len(set(combinations)) or set(combinations) != expected:
            raise ValueError
        return cases
    except (OSError, UnicodeError, ValueError, TypeError, ValidationError):
        raise ValueError("legal_eval_cases_invalid") from None


def summarize(hits: int, labeled_cases: int, total_cases: int) -> dict:
    if labeled_cases == 0:
        return {
            "status": "not_measured",
            "labeled_cases": 0,
            "total_cases": total_cases,
            "hits": 0,
            "hit_rate": None,
        }
    return {
        "status": "measured",
        "labeled_cases": labeled_cases,
        "total_cases": total_cases,
        "hits": hits,
        "hit_rate": round(hits / labeled_cases, 4),
    }


def evaluate(cases: list[LegalEvalCase], lookup: LegalInfoLookup) -> dict:
    labeled = [case for case in cases if case.expected_source_ids]
    if not labeled:
        return summarize(0, 0, len(cases))
    hits = 0
    for case in labeled:
        result = lookup.lookup(
            LegalInfoArgs(
                incident_type=case.incident_type,
                red_flags=case.red_flags,
                subject=case.subject,
            ),
            AnalysisToolContext(
                country="lk",
                region_bucket="countrywide",
                language=case.language,
            ),
        )
        retrieved = {passage.source_id for passage in result.passages}
        if retrieved.intersection(case.expected_source_ids):
            hits += 1
        lookup.take_materialized_results()
    return summarize(hits, len(labeled), len(cases))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path("data/legal/eval/cases.template.json"),
    )
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
        if any(case.expected_source_ids for case in cases):
            lookup = LegalInfoLookup(LegalInfoRepository())
            result = evaluate(cases, lookup)
        else:
            result = summarize(0, 0, len(cases))
    except (OSError, ValueError, ValidationError):
        sys.stderr.write("legal_eval_invalid\n")
        return 2
    except Exception:
        sys.stderr.write("legal_eval_unavailable\n")
        return 3
    sys.stdout.write(json.dumps(result, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
