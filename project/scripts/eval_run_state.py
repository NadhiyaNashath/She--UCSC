"""Small helper for scripts/run_unseen_evals.ps1: is a diagnosis run finished?

    python scripts/eval_run_state.py state   <label> <ablation>   -> missing | incomplete | complete
    python scripts/eval_run_state.py summary <label> <ablation>   -> one line of results

A run is incomplete while any case was not run, or failed because the provider refused it
(rate limit, or a rejected key: PROCESSING_UNAVAILABLE); those are exactly the cases
--resume retries on the next key.
"""

import json
import sys
from pathlib import Path

RETRY_ON_NEXT_KEY = {"RATE_LIMITED", "PROCESSING_UNAVAILABLE"}
DIAGNOSIS_DIR = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "diagnosis"


def load(label: str, ablation: str, root: Path = DIAGNOSIS_DIR) -> dict | None:
    path = root / label / f"{ablation}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def state(payload: dict | None) -> str:
    if payload is None:
        return "missing"
    limited = any(RETRY_ON_NEXT_KEY & set(case.get("reason_codes") or []) for case in payload.get("failed_cases", []))
    return "incomplete" if payload.get("not_run") or limited else "complete"


def summary(payload: dict | None) -> str:
    if payload is None:
        return "not run"
    used = payload["call_metrics"]
    return (f"{payload['completed_jobs']}/{payload['case_count']} finished, "
            f"{len(payload.get('not_run') or [])} not run, {used['call_count']} calls, "
            f"{used['total_tokens']:,} tokens ({state(payload)})")


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] not in ("state", "summary"):
        print(__doc__)
        return 2
    payload = load(sys.argv[2], sys.argv[3])
    print(state(payload) if sys.argv[1] == "state" else summary(payload))
    return 0


if __name__ == "__main__":
    sys.exit(main())
