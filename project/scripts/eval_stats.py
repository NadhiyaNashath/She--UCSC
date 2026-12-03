"""Offline statistics for incident-analysis eval results (no model calls).

Wilson 95% intervals per metric and exact McNemar tests on paired per-case
outcomes. A failed (unfinished) case counts as wrong, as in run_eval.py.

Usage:
  python scripts/eval_stats.py A.json B.json [C.json ...] [--cases tests/eval/cases.jsonl]
Each JSON is a run_eval/run_diagnosis_eval payload (or anything with a
"results" list of {id, predicted}). The first file is the reference for McNemar.
"""

import argparse
import json
import math
from pathlib import Path

FIELDS = ("incident_type", "severity", "escalated")


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value: binomial(b + c, 0.5) on discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def outcomes(path: Path, cases: list[dict]) -> dict[str, dict[str, bool]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in data["results"]}
    table = {}
    for case in cases:
        result = by_id.get(case["id"])
        predicted = result.get("predicted") if result else None
        table[case["id"]] = {
            field: bool(predicted) and predicted[field] == case["expected"][field] for field in FIELDS
        }
    return table


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--cases", type=Path, default=Path(__file__).resolve().parents[1] / "tests/eval/cases.jsonl")
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.cases.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [c["id"] for c in cases]
    tables = {path.stem: outcomes(path, cases) for path in args.runs}
    report = {"n": len(cases), "metrics": {}, "mcnemar_vs_first": {}}
    for name, table in tables.items():
        report["metrics"][name] = {}
        for field in FIELDS:
            k = sum(table[i][field] for i in ids)
            low, high = wilson(k, len(ids))
            report["metrics"][name][field] = {"correct": k, "accuracy": k / len(ids), "wilson95": [low, high]}
    first = next(iter(tables))
    for name, table in list(tables.items())[1:]:
        report["mcnemar_vs_first"][f"{first} vs {name}"] = {}
        for field in FIELDS:
            b = sum(tables[first][i][field] and not table[i][field] for i in ids)
            c = sum(table[i][field] and not tables[first][i][field] for i in ids)
            report["mcnemar_vs_first"][f"{first} vs {name}"][field] = {
                "only_first_right": b, "only_second_right": c, "p_exact": mcnemar_exact(b, c),
                "first_right_cases": [i for i in ids if tables[first][i][field] and not table[i][field]],
                "second_right_cases": [i for i in ids if table[i][field] and not tables[first][i][field]],
            }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
