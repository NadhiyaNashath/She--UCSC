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
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_stats import mcnemar_exact, wilson  # noqa: E402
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


# Groq list price for openai/gpt-oss-20b, USD per 1M input / output tokens
# (third-party price trackers, latest checked 2026-11-19; see operating_cost.py).
DEFAULT_PRICES = (0.075, 0.30)
# Human rate: Sri Lanka DCS 2025 average gross monthly salary, Rs 65,325, over
# 173.3 working hours a month (40 h x 52 / 12), at Rs 300 per USD.
HUMAN_LKR_PER_MONTH = 65_325
HUMAN_HOURS_PER_MONTH = 40 * 52 / 12
LKR_PER_USD = 300
HUMAN_USD_PER_HOUR = HUMAN_LKR_PER_MONTH / HUMAN_HOURS_PER_MONTH / LKR_PER_USD

FIELDS = ("incident_type", "severity", "escalated")
FIELD_NAMES = {"incident_type": "Type", "severity": "Severity", "escalated": "Escalate yes/no"}
REFERENCE = "classifier_only"  # the single agent every other row is paired against
ALPHA = 0.05

# Facts about specific recorded runs that the JSON does not carry. Keyed by the
# run's generated_at, so a re-run never inherits an old run's caveats; a run
# without an entry is reported as "not reviewed".
RUN_NOTES = {
    "classifier_only": ("2026-11-29T13:20", [
        "The classifier prompt has no severity rubric, unlike the multi-agent stages, so this is "
        "not the proposal's single-agent baseline (one prompt that carries the rubric).",
        "Classifier output varies between runs of the same prompt: `medium_si_01` changed type in "
        "re-runs, so one run can move a figure by a case (2.8 points).",
    ]),
    "classifier_assessor": ("2026-11-28T18:22", [
        "Run a day before the others.",
        "Predates Fixes 1-3: the assessor read the untranslated source text and the classifier's red "
        "flags, and a recurring JSON slip failed 3 cases.",
    ]),
    "full_pipeline": ("2026-11-29T13:10", [
        "8 of the 32 finished cases were carried over from an earlier run (`--resume`), so the row "
        "mixes two runs.",
        "Describes the code before Fixes 1-4 (2026-12-01) and before critic-v2/reviser-v3 and the "
        "critic gates (2026-12-04). It does not measure the current pipeline.",
        "4 cases did not finish (3 assessor JSON slips, 1 off-schema reviser reply); they count as wrong "
        "here, although in production a failed analysis opens an officer case.",
    ]),
}


def _git_date(path):
    try:
        out = subprocess.run(["git", "log", "--diff-filter=A", "--format=%ad", "--date=short", "--", str(path)],
                             cwd=path.parent, capture_output=True, text=True, check=True).stdout.split()
        return out[-1] if out else "not recorded"
    except Exception:
        return "not recorded"


def _pct(value):
    return f"{value:.1%}"


def _correct(cases, results):
    by_id = {result["id"]: result for result in results}
    table = {}
    for case in cases:
        predicted = by_id.get(case["id"], {}).get("predicted")
        table[case["id"]] = {field: bool(predicted) and predicted[field] == case["expected"][field]
                             for field in FIELDS}
    return table


def _row(name, source, cases, results, seconds, calls, tokens, notes, cost=None):
    metrics = _metrics(cases, results)
    n = len(cases)
    correct = _correct(cases, results)
    accuracy = {}
    for field in FIELDS:
        k = sum(correct[case["id"]][field] for case in cases)
        low, high = wilson(k, n)
        accuracy[field] = (k, f"{_pct(k / n)} ({k}/{n}; CI {low:.0%}-{high:.0%})")
    escalation = metrics["escalation"]
    positives = escalation["true_positive"] + escalation["false_negative"]
    rated = sum(case["expected"]["severity"] != "unknown" for case in cases)
    return {
        "name": name, "source": source, "n": n, "completed": metrics["completed_case_count"],
        "correct": correct, "accuracy": accuracy,
        "under": f"{metrics['under_severity_error_count']} of {rated}",
        "recall": "N/A" if not positives else f"{escalation['true_positive']}/{positives}",
        "seconds": f"{statistics.median(seconds):.1f}" if seconds else "not recorded",
        "calls": "-" if calls is None else str(calls), "tokens": "-" if tokens is None else str(tokens),
        "cost": cost or ("-", "-"),
        "notes": notes,
    }


def _significance(reference, other, field, case_ids):
    first_only = sum(reference["correct"][i][field] and not other["correct"][i][field] for i in case_ids)
    other_only = sum(other["correct"][i][field] and not reference["correct"][i][field] for i in case_ids)
    p = mcnemar_exact(first_only, other_only)
    verdict = "not significant" if p >= ALPHA else "significant"
    return f"{other_only}-{first_only}, p = {p:.2f}, {verdict}", p


def score(cases, prices):
    case_ids = [case["id"] for case in cases]
    languages = statistics_counter(case["language"] for case in cases)
    severities = statistics_counter(case["expected"]["severity"] for case in cases)
    positives = sum(case["expected"]["escalated"] for case in cases)
    case_line = (f"{len(cases)} cases ({', '.join(f'{v} {k}' for k, v in severities.items())}; "
                 f"{', '.join(f'{v} {k}' for k, v in languages.items())}; {positives} should escalate)")

    rows = []
    for variant in VARIANTS:
        path = EVIDENCE_DIR / f"analysis_eval_{variant}.json"
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        results = payload["results"]
        # Time waiting on the model for a finished case; pauses between calls are excluded.
        seconds = [sum(call["latency_ms"] for call in calls) / 1000
                   for calls in (result["call_metrics"]["calls"] for result in results if result["completed"])
                   if calls and all(call.get("latency_ms") is not None for call in calls)]
        used = payload["call_metrics"]
        stamp, notes = RUN_NOTES.get(variant, ("", []))
        if not payload["generated_at"].startswith(stamp) or not stamp:
            notes = ["Run-specific limitations not reviewed for this run."]
        untimed = sum(result["completed"] for result in results) - len(seconds)
        runs = (f"1 run + {untimed} cases carried over from an earlier run" if seconds and untimed
                else "1 run")
        source = f"`{payload['primary_model']}`, {payload['generated_at'][:10]}, {runs}, {len(cases)} cases"
        tokens = used["prompt_tokens"] + used["completion_tokens"]
        total = (used["prompt_tokens"] * prices[0] + used["completion_tokens"] * prices[1]) / 1e6
        cost = (f"${total / len(cases):.5f}", f"${total:.4f}")
        rows.append(_row(variant, source, cases, results, seconds, used["call_count"], tokens, notes, cost))
    raters = sorted(HUMAN_DIR.glob("rater_*.csv"))
    for path in raters:
        results, seconds = read_rater(path, cases)
        source = f"person, sheet committed {_git_date(path)}, 1 pass, {len(cases)} cases"
        notes = ["Self-timed with a stopwatch; not comparable with model latency.",
                 "Decided escalation themselves from the written rule; the models' escalation is computed "
                 "by code from their type, severity and red flags."]
        per_case = statistics.median(seconds) / 3600 * HUMAN_USD_PER_HOUR if seconds else None
        cost = ((f"${per_case:.4f}", f"${per_case * len(cases):.2f} (36 x median)") if per_case is not None
                else ("not recorded", "not recorded"))
        rows.append(_row(path.stem, source, cases, results, seconds, None, None, notes, cost))

    reference = next((row for row in rows if row["name"] == REFERENCE), None)
    tests = {}
    if reference is not None:
        for row in rows:
            if row is not reference:
                tests[row["name"]] = {field: _significance(reference, row, field, case_ids) for field in FIELDS}
    any_significant = any(p < ALPHA for fields in tests.values() for _, p in fields.values())

    lines = [
        "# Benchmark: single agent, multi-agent and people", "",
        "## Read this first", "",
        f"- **Case set:** {case_line}. Short, fictional, written by the team; expected answers are the "
        "team's labels and have not been independently reviewed.",
        "- **Every model row is a single run** with `openai/gpt-oss-20b` (Groq, temperature 0); "
        "`full_pipeline` also carries over cases from an earlier run. No row has been repeated, so "
        "run-to-run variation is not measured.",
        "- **The multi-agent rows describe old code.** All model runs predate the fixes made from "
        "2026-12-01 to 2026-12-04 (see [the diagnosis](../../../docs/multi-agent-diagnosis.md)). "
        "Fresh same-day runs with 3 repeats are scheduled but not done.",
        ("- **No difference in this file is statistically significant.** Every paired comparison with the "
         f"single agent (exact McNemar test, two-sided, alpha = {ALPHA}) has p >= {ALPHA}. Do not read any "
         "row as better or worse than another from these numbers."
         if not any_significant else
         "- **Some differences are significant; see the paired tests below.** All others are not."),
        "- **These cases leaked into the assessor prompt.** All 8 of its few-shot examples paraphrase "
        "cases here (one verbatim), so the `classifier_assessor` and `full_pipeline` rows are optimistic. "
        "The held-out set (48 cases) has no model runs in this file yet.",
        "", "## Results", "",
        "Accuracy counts an unfinished case as wrong, over all cases. CI is the Wilson 95% interval. "
        "Escalation recall is caught / should escalate, over finished cases. Under-rated counts finished "
        "cases rated below their expected low/medium/high severity.", "",
        "| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | "
        "Escalation recall |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(f"| {row['name']} | {row['source']} | {row['completed']}/{row['n']} | "
                     f"{row['accuracy']['incident_type'][1]} | {row['accuracy']['severity'][1]} | "
                     f"{row['accuracy']['escalated'][1]} | {row['under']} | {row['recall']} |")

    if tests:
        lines += ["", f"## Is any difference real? Paired tests against `{REFERENCE}`", "",
                  f"Same {len(cases)} cases, each row against the single agent's run of "
                  f"{reference['source'].split(', ')[1]}. Cells read *cases only this row got right - cases only "
                  f"`{REFERENCE}` got right*, then the exact McNemar p-value.", "",
                  "| Who | " + " | ".join(FIELD_NAMES[f] for f in FIELDS) + " |",
                  "|---|" + "---|" * len(FIELDS)]
        for name, fields in tests.items():
            lines.append(f"| {name} | " + " | ".join(fields[f][0] for f in FIELDS) + " |")
        lines += ["", "With 36 cases, one case is 2.8 points and the 95% intervals above span about "
                  "20-30 points, so differences of a few cases cannot be told apart from noise. "
                  "The diagnosis estimates about 85 cases to detect a 10-point paired difference and "
                  "about 220 for 5 points."]

    lines += ["", "## Time and cost per case", "",
              "Each figure is from the same single run or pass as its row above.", "",
              "| Who | Model, date, runs, cases | Median seconds per finished case | Model calls | Tokens | "
              "Cost per case (USD) | Cost for all 36 cases (USD) |",
              "|---|---|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['name']} | {row['source']} | {row['seconds']} | {row['calls']} | {row['tokens']} | "
                     f"{row['cost'][0]} | {row['cost'][1]} |")
    lines += ["", "- **Model cost** is the run's measured input and output tokens at Groq's list price for "
              f"`openai/gpt-oss-20b`, ${prices[0]} / ${prices[1]} per 1M input / output tokens (third-party "
              "price trackers, latest checked 2026-11-19; Groq's own page not read directly). It includes "
              "retries and failed cases, divided over all 36 cases. The runs themselves used Groq's free tier, so "
              "this is what they would cost on a paid key.",
              f"- **People cost** is the median time at **${HUMAN_USD_PER_HOUR:.2f} an hour**: the Sri Lanka "
              f"Department of Census and Statistics 2025 average gross monthly salary of Rs {HUMAN_LKR_PER_MONTH:,} "
              f"(as reported in the press), over {HUMAN_HOURS_PER_MONTH:.1f} working hours a month, at an assumed Rs "
              f"{LKR_PER_USD} per USD. It is wages only: no overheads, training or supervision. An officer "
              "or caseworker may earn more; the cost scales linearly with the rate.",
              "- Model seconds are time spent waiting for the provider only, and depend on its load and rate "
              "limits on that day. People timed themselves with a stopwatch.",
              "- The model rows describe old code (see above); the current pipeline makes a similar number "
              "of calls, but this has not been re-measured."]

    lines += ["", "## Limitations of each row", ""]
    for row in rows:
        lines.append(f"**{row['name']}** ({row['source']})")
        lines += [f"- {note}" for note in row["notes"]]
        lines.append("")
    lines += ["## Limitations of the whole benchmark", "",
              f"- {len(cases)} cases, {languages.get('en', 0)} of them English; {languages.get('si', 0)} Sinhala "
              f"and {languages.get('ta', 0)} Tamil cases cannot support any per-language claim.",
              f"- Only {positives} cases should escalate, so each miss moves escalation recall by "
              f"{1 / positives:.1%}." if positives else "- No case should escalate.",
              "- Theft, indecent exposure, unsafe environment and other are not covered at all.",
              "- One run per model row, on two different days; nothing here measures repeatability.",
              "- Not included: the diagnosis's post-fix \"composite\" figures. They stitch together "
              "results from several runs and are leaked, so they are not a benchmark result.", ""]

    path = EVIDENCE_DIR / "benchmark_summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    HUMAN_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = HUMAN_DIR / "comparison.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Who", "Source (model, date, runs, cases)", "Finished",
                         *(f"{FIELD_NAMES[f]} accuracy all cases (count; Wilson 95% CI)" for f in FIELDS),
                         *(f"{FIELD_NAMES[f]} vs {REFERENCE} (McNemar)" for f in FIELDS),
                         "Under-rated severity", "Escalation recall", "Median seconds per case",
                         "Model calls", "Tokens"])
        for row in rows:
            versus = tests.get(row["name"])
            writer.writerow([row["name"], row["source"], f"{row['completed']}/{row['n']}",
                             *(row["accuracy"][f][1] for f in FIELDS),
                             *((versus[f][0] for f in FIELDS) if versus else ("reference",) * len(FIELDS)),
                             row["under"], row["recall"], row["seconds"], row["calls"], row["tokens"]])
    print("\n".join(lines))
    print(f"\nCSV comparison: {csv_path}")


def statistics_counter(values):
    counts = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("sheet", "score"))
    parser.add_argument("--usd-per-million", nargs=2, type=float, metavar=("INPUT", "OUTPUT"),
                        default=DEFAULT_PRICES,
                        help="Provider price per million input and output tokens (default: Groq gpt-oss-20b).")
    args = parser.parse_args()
    cases = _load_cases()
    if args.command == "sheet":
        write_sheet(cases)
    else:
        score(cases, args.usd_per_million)


if __name__ == "__main__":
    main()
