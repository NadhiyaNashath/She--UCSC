"""Build the blind sheet people label, and score every benchmark variant alike.

    python scripts/human_benchmark.py sheet   # write docs/evidence/human/blank_sheet.csv
    python scripts/human_benchmark.py score   # write docs/evidence/benchmark_summary.md
                                             # and docs/evidence/human/comparison.csv

Each rater copies the blank sheet to docs/evidence/human/rater_<n>.csv and fills
it in. No model is called by either command.
"""

import argparse
import csv
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_eval import EVIDENCE_DIR, VARIANTS, _load_cases, _metrics  # noqa: E402

HUMAN_DIR = EVIDENCE_DIR / "human"
COLUMNS = ["item", "report_text", "incident_type", "severity", "escalate", "seconds"]
TYPES = {"verbal_harassment", "physical_harassment", "stalking", "indecent_exposure", "sexual_assault",
         "assault", "threat", "theft", "unsafe_environment", "other", "unknown", "garbage"}
SEVERITIES = {"low", "medium", "high", "unknown"}
# Fixed, so item numbers always map to the same cases. Case ids name the answer,
# so raters see only the item number.
SHUFFLE_SEED = 2026


def items(cases):
    shuffled = list(cases)
    # Not a security use: a fixed, reproducible order is the requirement, and the
    # completed rater sheets are scored by mapping item numbers back through it.
    random.Random(SHUFFLE_SEED).shuffle(shuffled)  # NOSONAR python:S2245
    return {f"H{number:02d}": case for number, case in enumerate(shuffled, start=1)}


def write_sheet(cases):
    HUMAN_DIR.mkdir(parents=True, exist_ok=True)
    path = HUMAN_DIR / "blank_sheet.csv"
    # utf-8-sig so that spreadsheet programs show Sinhala and Tamil correctly.
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for item, case in items(cases).items():
            writer.writerow({"item": item, "report_text": case["text"]})
    print(f"Wrote {path}")


def read_rater(path, cases):
    """One rater's answers in the same shape as a model variant's results."""
    by_item = items(cases)
    answers, seconds = {}, []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            item = row["item"].strip()
            kind, severity, escalate = (row[name].strip().lower()
                                        for name in ("incident_type", "severity", "escalate"))
            if not (kind or severity or escalate):
                continue  # left blank: counted as not completed
            if item not in by_item or kind not in TYPES or severity not in SEVERITIES or escalate not in {"yes", "no"}:
                raise SystemExit(f"{path.name}, {item}: check incident_type, severity and escalate (yes or no)")
            answers[by_item[item]["id"]] = {"incident_type": kind, "severity": severity,
                                            "escalated": escalate == "yes"}
            if row["seconds"].strip():
                seconds.append(float(row["seconds"]))
    results = [{"id": case["id"], "completed": case["id"] in answers, "predicted": answers.get(case["id"])}
               for case in cases]
    return results, seconds


def row_values(name, cases, results, seconds, calls, tokens_in, tokens_out, prices):
    metrics = _metrics(cases, results)
    done = metrics["completed_case_count"]
    cells = [name, f"{done}/{len(cases)}"]
    for field in ("incident_type", "severity", "escalated"):
        correct = metrics["field_accuracy"][field]["correct"]
        completed = f"{correct / done:.1%}" if done else "N/A"
        cells.append(f"{correct / len(cases):.1%} ({completed})")
    recall = metrics["escalation"]["recall"]
    cells += [str(metrics["under_severity_error_count"]), "N/A" if recall is None else f"{recall:.1%}",
              f"{statistics.median(seconds):.1f}" if seconds else "not recorded",
              str(calls) if calls is not None else "-",
              str(tokens_in + tokens_out) if tokens_in is not None else "-"]
    if prices:
        cost = None if tokens_in is None else (tokens_in * prices[0] + tokens_out * prices[1]) / 1_000_000
        cells.append("not measured" if cost is None else f"{cost:.4f}")
    return cells


def row(name, cases, results, seconds, calls, tokens_in, tokens_out, prices):
    return "| " + " | ".join(row_values(name, cases, results, seconds, calls, tokens_in, tokens_out, prices)) + " |"


def score(cases, prices):
    header = ["Who", "Completed", "Type", "Severity", "Escalation", "Under-rated severity",
              "Escalation recall", "Median seconds per case", "Model calls", "Tokens"]
    if prices:
        header.append("Model cost (USD)")
    lines = ["# Benchmark: single agent, multi-agent and people", "",
             f"The same {len(cases)} fictional cases. Accuracy is over **all cases**, an unfinished case counting "
             "as wrong; the figure in brackets is over completed cases only. Escalation recall and under-rated "
             "severity are over completed cases.", "",
             "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    conditions = []
    comparison_rows = []
    for variant in VARIANTS:
        path = EVIDENCE_DIR / f"analysis_eval_{variant}.json"
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        results = payload["results"]
        # Time spent waiting on the model for a finished case; pauses between calls are not counted.
        # Runs made before calls were timed have no time to report.
        seconds = [sum(call["latency_ms"] for call in calls) / 1000
                   for calls in (result["call_metrics"]["calls"] for result in results if result["completed"])
                   if calls and all(call.get("latency_ms") is not None for call in calls)]
        used = payload["call_metrics"]
        cells = row_values(variant, cases, results, seconds, used["call_count"], used["prompt_tokens"],
                           used["completion_tokens"], prices)
        comparison_rows.append(cells)
        lines.append("| " + " | ".join(cells) + " |")
        untimed = sum(result["completed"] for result in results) - len(seconds)
        carried = (f" {untimed} finished cases were carried over from an earlier run without timing."
                   if seconds and untimed else "")
        conditions.append(f"- `{variant}`: run {payload['generated_at'][:16]} UTC, model "
                          f"`{payload['primary_model']}`, {payload['case_retries']} retry per failed case.{carried}")
    raters = sorted(HUMAN_DIR.glob("rater_*.csv"))
    for path in raters:
        results, seconds = read_rater(path, cases)
        cells = row_values(path.stem, cases, results, seconds, None, None, None, prices)
        comparison_rows.append(cells)
        lines.append("| " + " | ".join(cells) + " |")
    if not raters:
        lines += ["", "**No human results yet.**"]
    lines += ["", "## Test conditions", "", *conditions,
              f"- People: {len(raters)} rater(s), blind to the expected answers, labelling from "
              "[the same rules](human/instructions.md) the agents are given.",
              "", "## Limitations", "",
              f"- {len(cases)} short, fictional cases, mostly English; expected answers written by the team.",
              "- Too small a set to show that a difference of a few points is real.",
              "- Model time depends on the provider's load and rate limits.", ""]
    path = EVIDENCE_DIR / "benchmark_summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    HUMAN_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = HUMAN_DIR / "comparison.csv"
    csv_header = list(header)
    for index in (2, 3, 4):
        csv_header[index] += " accuracy all cases (completed cases)"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(csv_header)
        writer.writerows(comparison_rows)
    print("\n".join(lines))
    print(f"\nCSV comparison: {csv_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("sheet", "score"))
    parser.add_argument("--usd-per-million", nargs=2, type=float, metavar=("INPUT", "OUTPUT"),
                        help="Provider price per million tokens, to report cost.")
    args = parser.parse_args()
    cases = _load_cases()
    if args.command == "sheet":
        write_sheet(cases)
    else:
        score(cases, args.usd_per_million)


if __name__ == "__main__":
    main()
