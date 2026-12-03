"""Run the incident classifier alone N times per case to measure label flip rates.

Uses exactly the inputs run_eval.py gives the classifier in every variant
(english_text, redacted_source_text, subject="me", time_period="unknown").
Writes docs/evidence/diagnosis/<label>/classifier_variance.json.

Usage: python scripts/classifier_variance.py --ids a,b,c --runs 5 --label followup
Cost: about 700 tokens per call (runs x cases calls).
"""

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import run_eval  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.modules.reports.provider_tools import (  # noqa: E402
    GroqIncidentAnalysisClassifier,
    collect_groq_call_telemetry,
)


async def main(args):
    cases = {case["id"]: case for case in run_eval._load_cases()}
    settings = get_settings()
    classifier = GroqIncidentAnalysisClassifier(settings)
    out = {"model": settings.groq_translation_model, "runs": args.runs, "cases": {}}
    for case_id in args.ids.split(","):
        case = cases[case_id]
        repo = run_eval.MemoryAnalysisRepository(case)
        samples = []
        for _ in range(args.runs):
            with collect_groq_call_telemetry() as telemetry:
                try:
                    result = await classifier.classify(**run_eval._input_arguments(repo))
                    samples.append({"incident_type": result.incident_type, "severity": result.severity,
                                    "red_flags": list(result.red_flags)})
                except Exception as error:
                    samples.append({"error": run_eval._error_code(error)})
            samples[-1]["tokens"] = telemetry.summary()["total_tokens"]
        types = Counter(s.get("incident_type", "ERROR") for s in samples)
        modal, modal_count = types.most_common(1)[0]
        out["cases"][case_id] = {
            "expected": case["expected"]["incident_type"],
            "type_counts": dict(types),
            "flip_rate": 1 - modal_count / len(samples),
            "correct_rate": types.get(case["expected"]["incident_type"], 0) / len(samples),
            "samples": samples,
        }
        print(case_id, dict(types), flush=True)
    path = run_eval.EVIDENCE_DIR / "diagnosis" / args.label / "classifier_variance.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ids", required=True)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--label", default="followup")
    asyncio.run(main(parser.parse_args()))
