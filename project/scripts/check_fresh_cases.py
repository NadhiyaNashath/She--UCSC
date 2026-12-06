"""Check a fresh eval case file, make a blind labelling sheet, and measure label agreement.

    python scripts/check_fresh_cases.py check  tests/eval/fresh_cases.jsonl
    python scripts/check_fresh_cases.py sheet  tests/eval/fresh_cases.jsonl
    python scripts/check_fresh_cases.py agree  tests/eval/fresh_cases.jsonl tests/eval/fresh_labels_2.csv

No model calls. See tests/eval/README_fresh_cases.md.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

TYPES = {"verbal_harassment", "physical_harassment", "stalking", "indecent_exposure", "sexual_assault",
         "assault", "threat", "theft", "unsafe_environment", "other", "unknown", "garbage"}
SEVERITIES = {"low", "medium", "high", "unknown"}
LANGUAGES = {"en", "si", "ta"}
FIELDS = ("incident_type", "severity", "escalated")


def load(path: Path) -> list[dict]:
    cases = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                cases.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise SystemExit(f"{path}:{number}: not valid JSON ({error.msg})")
    return cases


def problems(cases: list[dict]) -> list[str]:
    found, seen = [], set()
    for case in cases:
        name = case.get("id", "<no id>")
        if name in seen:
            found.append(f"{name}: duplicate id")
        seen.add(name)
        expected = case.get("expected") or {}
        if not str(case.get("text", "")).strip():
            found.append(f"{name}: empty text")
        if case.get("language") not in LANGUAGES:
            found.append(f"{name}: language must be one of {sorted(LANGUAGES)}")
        if expected.get("incident_type") not in TYPES:
            found.append(f"{name}: unknown incident_type {expected.get('incident_type')!r}")
        if expected.get("severity") not in SEVERITIES:
            found.append(f"{name}: unknown severity {expected.get('severity')!r}")
        if not isinstance(expected.get("escalated"), bool):
            found.append(f"{name}: escalated must be true or false")
        if expected.get("incident_type") == "garbage" and expected.get("severity") != "unknown":
            found.append(f"{name}: garbage must have severity unknown")
        if expected.get("severity") == "high" and expected.get("escalated") is False:
            found.append(f"{name}: high severity must be escalated")
    return found


def kappa(first: list[str], second: list[str]) -> float | None:
    """Cohen's kappa for two raters over the same items."""
    n = len(first)
    if n == 0:
        return None
    observed = sum(a == b for a, b in zip(first, second)) / n
    counts_a, counts_b = Counter(first), Counter(second)
    expected = sum(counts_a[label] * counts_b[label] for label in set(first) | set(second)) / (n * n)
    return None if expected == 1 else (observed - expected) / (1 - expected)


def check(path: Path) -> int:
    cases = load(path)
    found = problems(cases)
    print(f"{len(cases)} cases")
    for field in ("severity", "incident_type"):
        print(f"{field}: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(c['expected'][field] for c in cases
                                                                         if c.get('expected')).items())))
    print("language: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(c.get('language') for c in cases).items())))
    print("\n".join(found) if found else "No problems found.")
    return 1 if found else 0


def sheet(path: Path) -> int:
    out = path.with_name(path.stem.replace("_cases", "") + "_labels_2.csv")
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "language", "text", *FIELDS])
        for case in load(path):
            writer.writerow([case["id"], case.get("language", ""), case["text"], "", "", ""])
    print(f"Blind sheet (texts only): {out}")
    return 0


def agree(path: Path, labels: Path) -> int:
    cases = {case["id"]: case["expected"] for case in load(path)}
    with labels.open(encoding="utf-8-sig", newline="") as handle:
        rows = {row["id"]: row for row in csv.DictReader(handle)}
    missing = sorted(set(cases) - set(rows))
    if missing:
        raise SystemExit(f"Second labeller did not label: {', '.join(missing)}")
    ids = sorted(cases)
    for field in FIELDS:
        first = [str(cases[i][field]).lower() for i in ids]
        second = [rows[i][field].strip().lower() for i in ids]
        same = sum(a == b for a, b in zip(first, second))
        value = kappa(first, second)
        print(f"{field}: {same}/{len(ids)} agree, Cohen's kappa = "
              + ("n/a" if value is None else f"{value:.2f}"))
    print("\nDisagreements (author | second labeller):")
    for i in ids:
        diff = [f"{f}: {cases[i][f]} | {rows[i][f]}" for f in FIELDS
                if str(cases[i][f]).lower() != rows[i][f].strip().lower()]
        if diff:
            print(f"  {i}: " + "; ".join(diff))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "sheet", "agree"))
    parser.add_argument("cases", type=Path)
    parser.add_argument("labels", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command == "check":
        return check(args.cases)
    if args.command == "sheet":
        return sheet(args.cases)
    if args.labels is None:
        parser.error("agree needs the second labeller's CSV")
    return agree(args.cases, args.labels)


if __name__ == "__main__":
    sys.exit(main())
