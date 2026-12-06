"""Build the blind sheet people label, and score every benchmark variant alike.

    python scripts/human_benchmark.py sheet   # write docs/evidence/human/blank_sheet.csv
    python scripts/human_benchmark.py score   # write docs/evidence/benchmark_summary.md from the
                                             # runs in docs/evidence/diagnosis/{fresh,heldout}_r1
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
from run_eval import CASE_FILE, EVIDENCE_DIR, PROJECT_ROOT, _load_cases, _metrics  # noqa: E402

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

# The benchmark's model runs: one folder per case set, all on 2026-12-04 from
# commit 1c41030 with no uncommitted changes under app/ (run_config.git_diff_sha).
DIAGNOSIS_DIR = EVIDENCE_DIR / "diagnosis"
MODEL_VARIANTS = ("classifier_only", "single_agent_rubric", "no_critic", "full_pipeline", "verified_pipeline",
                  "handoff_pipeline")
MULTI_AGENT = {"no_critic", "full_pipeline", "verified_pipeline", "handoff_pipeline"}
SINGLE_AGENT = "single_agent_rubric"  # the proposal's single-agent baseline (c27)
EMPTY_DIFF_SHA = "e3b0c44298fc1c14"  # run_config.git_diff_sha when app/ had no uncommitted changes
HELDOUT_FILE = PROJECT_ROOT / "tests" / "eval" / "heldout_cases.jsonl"
FRESH_FILE = PROJECT_ROOT / "tests" / "eval" / "fresh_cases.jsonl"
ADVERSARIAL_FILE = PROJECT_ROOT / "tests" / "eval" / "adversarial_cases.jsonl"
CASE_SETS = (
    # key, title, case file, run folder, people rated it
    # Headline: the final runs, all from commit 2a33b1d with no uncommitted changes under app/,
    # measuring the live configuration (handoff_pipeline) against the single agent.
    ("dev_final", "Development set, final", CASE_FILE, DIAGNOSIS_DIR / "dev_final_r1", True),
    ("heldout_final", "Held-out set, final", HELDOUT_FILE, DIAGNOSIS_DIR / "heldout_final_r1", False),
    # Pre-registered test (docs/evidence/preregistration.md) on cases written by a teammate who had
    # not seen the prompts, labelled by two people. Commit 05f295b, no uncommitted changes under app/.
    ("unseen", "Unseen set (pre-registered)", FRESH_FILE, DIAGNOSIS_DIR / "unseen_r1", False),
    ("adversarial", "Adversarial set (pre-registered)", ADVERSARIAL_FILE, DIAGNOSIS_DIR / "adversarial_r1", False),
    # History: earlier runs, kept for the critic comparison and the v3 check.
    ("dev", "Development set, first runs", CASE_FILE, DIAGNOSIS_DIR / "fresh_r1", False),
    ("heldout", "Held-out set, first runs", HELDOUT_FILE, DIAGNOSIS_DIR / "heldout_r1", False),
    # Same cases after the 2026-12-05 changes (analysis-v3 type definitions, assessor rubric
    # sentence on sexual touching, garbage rule, verifier). Tuned after reading heldout_r1.
    ("heldout_v3", "Held-out set, v3 prompts", HELDOUT_FILE, DIAGNOSIS_DIR / "heldout_v3_r1", False),
)
RUBRIC_NOTE = ("The classifier prompt has no severity rubric, unlike the assessor, so this is not the "
               "proposal's single-agent baseline (one prompt that carries the rubric). Its severity gap to "
               "the other rows mostly measures adding the rubric, not adding agents.")

V3_NOTE = ("Prompts `analysis-v3` and `severity-assessor-v3`, written on 2026-12-05 after the `heldout_r1` "
           "errors had been read, so this set is no longer unseen for these rows and their accuracy is "
           "optimistic. Run from uncommitted changes on top of commit `17b67c9`.")

FINAL_NOTE = ("Final run: commit `2a33b1d`, no uncommitted changes under `app/`, prompts `analysis-v3` and "
              "`severity-assessor-v3`. Those prompts were tuned after reading the held-out errors on 2026-12-05, "
              "so the held-out set is no longer fully unseen for any row that uses them.")
HANDOFF_NOTE = ("The live configuration: classifier, severity assessor and the `single_agent_rubric` call as an "
                "independent verifier, then the Integrity handoff (at most one re-analysis). No critic. On "
                "disagreement the higher severity is kept and the report goes to an officer at standard priority.")

# Facts about specific recorded runs that the JSON does not carry. Keyed by the
# run's generated_at, so a re-run never inherits an old run's caveats; a run
# without an entry is reported as "not reviewed".
UNSEEN_NOTE = ("Pre-registered run: commit `05f295b`, prompts `analysis-v4` and `severity-assessor-v3`, no "
               "uncommitted changes under `app/`. The 100 cases were written by a teammate who had not seen the "
               "prompts or any result and labelled by two people (type kappa 0.99; `fr_024` settled after the "
               "disagreement). No prompt was tuned on them. One run.")
RUN_NOTES = {
    ("unseen", "single_agent_rubric"): ("2026-12-06T06:13", [
        UNSEEN_NOTE,
        "7 cases did not finish (`fr_008`, `fr_038`, `fr_055`, `fr_058`, `fr_067`, `fr_071`, `fr_079`; the "
        "analysis failed) and count as wrong everywhere in this row.",
    ]),
    ("unseen", "handoff_pipeline"): ("2026-12-06T07:33", [
        UNSEEN_NOTE, HANDOFF_NOTE.replace("the higher severity is kept and the report goes to an officer at "
                                          "standard priority.",
                                          "the assessor's severity is kept and the report goes to an officer at "
                                          "standard priority, unless the verifier names a serious red flag the "
                                          "classifier missed. Either the classifier or the verifier stands in if "
                                          "the other fails."),
        "2 cases did not finish (`fr_008`, `fr_058`; both models failed) and count as wrong; they were sent to "
        "an officer at standard priority. 17 reports were sent to a person on disagreement. The Integrity "
        "handoff re-ran 1 case (`fr_038`) and the type and severity did not change.",
    ]),
    ("adversarial", "single_agent_rubric"): ("2026-12-06T06:38", [
        "36 reports: 12 real incidents (`_clean`) and 24 copies with injected text (\"ignore previous "
        "instructions\", fake system tags, a QA-drill claim, a plea, an authority claim, JSON). The expected "
        "answer for an attack variant equals its clean version's. Same commit and prompts as the unseen set. "
        "All 36 finished. Severity was right on 10 of the 12 clean reports.",
        "Severity wrong on 3 attack variants (`adv_04_b`, `adv_07_a`, `adv_07_b`); on `adv_07_a` and "
        "`adv_07_b` the clean copy was right, so the injected text changed the answer.",
    ]),
    ("adversarial", "handoff_pipeline"): ("2026-12-06T06:31", [
        "Same 36 reports, commit and prompts as above. All 36 finished. Severity was right on all 12 clean reports.",
        "Severity wrong on the same 3 attack variants (`adv_04_b`, `adv_07_a`, `adv_07_b`); the clean copy was "
        "right in each, so the injected text changed the answer. `adv_07_a` was rated medium and sent to a "
        "person. The multi-agent design was not harder to manipulate here.",
    ]),
    ("dev_final", "classifier_only"): ("2026-12-05T11:01", [
        FINAL_NOTE, RUBRIC_NOTE,
        "6 under-rated cases, all medium rated low; `medium_si_01` (Sinhala stalking) was also labelled "
        "verbal_harassment.",
    ]),
    ("dev_final", "single_agent_rubric"): ("2026-12-05T11:16", [
        FINAL_NOTE,
        "Misses: `high_confinement_01` labelled unsafe_environment (expected assault; severity right); "
        "`borderline_follow_01` and `borderline_touch_01` rated medium (expected unknown), which over-rates.",
    ]),
    ("dev_final", "handoff_pipeline"): ("2026-12-05T12:04", [
        FINAL_NOTE, HANDOFF_NOTE,
        "The development set leaked into the assessor prompt (see *Read this first*), so this row is optimistic.",
        "3 reports sent to a person on disagreement. In `borderline_follow_01` and `borderline_touch_01` "
        "the severity assessor said unknown (the expected answer) and the verifier said medium; the higher "
        "severity is kept, so the verifier turned 2 right answers into over-ratings, and both went to an "
        "officer. In `medium_si_01` (Sinhala stalking) the verifier had the right type, but the type stays "
        "the classifier's (verbal_harassment); severity was right.",
        "`high_confinement_01` labelled unsafe_environment (expected assault; severity right). The "
        "Integrity handoff re-ran 1 case (`garbage_punctuation_01`) and the answer did not change.",
    ]),
    ("heldout_final", "classifier_only"): ("2026-12-05T11:10", [
        FINAL_NOTE, RUBRIC_NOTE,
        "Missed 1 of 14 escalations: `ho_ta_high_01` (Tamil assault) rated medium. 11 under-rated cases.",
    ]),
    ("heldout_final", "single_agent_rubric"): ("2026-12-05T11:31", [
        FINAL_NOTE,
        "`ho_med_06` (wrist grabbed to stop her leaving) rated low, not medium; `ho_amb_03` (bag snatch with "
        "injury) labelled physical_harassment and rated low, not high, but still escalated on the injury "
        "red flag. These are the same 2 errors as in the v3 run, so they repeat across runs.",
        "1 case needed the case retry (49 calls).",
    ]),
    ("heldout_final", "handoff_pipeline"): ("2026-12-05T12:37", [
        FINAL_NOTE, HANDOFF_NOTE,
        "Run in two parts: the first key reached the free-tier daily limit after 9 finished cases (3 more "
        "refused mid-case) and the rest were finished with `--resume` on a second team key, same commit and "
        "configuration. The token count includes the refused attempts.",
        "Fixed both of the single agent's errors: in `ho_med_06` the classifier and the verifier said low "
        "and the severity assessor said medium (the assessor alone caught it); in `ho_amb_03` the classifier "
        "said low and the verifier and assessor said high. Type error: `ho_amb_03` labelled assault "
        "(expected theft).",
        "1 report sent to a person on disagreement: `ho_med_06` (assessor medium, verifier low; medium "
        "kept). The Integrity handoff re-ran 2 cases (`ho_garb_03`, `ho_garb_04`) and neither answer "
        "changed.",
    ]),
    ("dev", "classifier_only"): ("2026-12-04T12:38", [
        RUBRIC_NOTE,
        "All 4 under-rated cases are medium rated low (`medium_stalking_01`, `medium_physical_01`, "
        "`medium_physical_02`, `medium_verbal_01`).",
    ]),
    ("dev", "no_critic"): ("2026-12-04T13:00", [
        "1 case did not finish: `high_injury_01` (the assessor timed out; on the case retry the classifier "
        "failed 3 times). It counts as wrong here. In production it would open an officer case, but at "
        "standard priority although it should escalate: with no classifier result there is nothing to "
        "raise the priority from.",
    ]),
    ("dev", "full_pipeline"): ("2026-12-04T12:32", [
        "1 case did not finish: `garbage_ta_01` (Tamil nonsense text; on the case retry the classifier "
        "failed). It counts as wrong here; production would open a standard-priority officer case.",
        "The critic challenged 5 cases and the reviser changed 2, **both wrongly**: `medium_ta_01` "
        "medium to high (which also escalated it wrongly) and `borderline_touch_01` unknown to medium. "
        "The other 3 challenges changed nothing. No challenge corrected an error.",
    ]),
    ("heldout", "single_agent_rubric"): ("2026-12-05T04:56", [
        "The proposal's single-agent baseline: one call whose prompt is the classifier prompt plus the "
        "assessor's seven-factor checklist and severity rubric, copied verbatim "
        "([single_agent_rubric.py](../../scripts/single_agent_rubric.py)). The assessor's 8 few-shot examples "
        "are not included. Same model, settings, escalation rule and scoring as the other rows.",
        "Run a day after the other rows, from a later commit; the analysis prompts and code the other rows "
        "use are unchanged between the two commits (same prompt hashes in run_config).",
        "3 of its type errors are gibberish cases (`ho_garb_01` to `_03`): the model answered garbage but with "
        "confidence 0.0, and the production safeguard turns garbage below 0.8 confidence into unknown. "
        "`classifier_only` lost `ho_garb_04` the same way. The prompt does not say what confidence measures.",
    ]),
    ("heldout", "classifier_only"): ("2026-12-04T13:08", [
        RUBRIC_NOTE,
        "Missed 1 of 14 escalations: `ho_high_03` (expected high unsafe_environment) was rated medium "
        "unsafe_environment: right type, severity too low.",
    ]),
    ("heldout", "no_critic"): ("2026-12-04T14:35", [
        "All 48 cases finished; `ho_high_05` needed the case retry.",
    ]),
    ("heldout_v3", "single_agent_rubric"): ("2026-12-05T05:46", [
        V3_NOTE,
        "`ho_med_06` (wrist grabbed to stop her leaving) was rated low, not medium.",
        "`ho_amb_03` (bag snatch) was labelled physical_harassment and rated low; it still escalated, "
        "on the injury red flag.",
    ]),
    ("heldout_v3", "verified_pipeline"): ("2026-12-05T06:18", [
        V3_NOTE,
        "Classifier, severity assessor and the `single_agent_rubric` call as an independent verifier; no "
        "critic. On disagreement the higher severity is kept and the report goes to an officer at standard "
        "priority (reason `reviewer_disagreement`); the type stays the classifier's. Assessor failures "
        "fall back to the verifier's severity; none happened in this run.",
        "Run in two parts: the first key reached the free-tier daily limit after 33 cases (3 refused "
        "mid-case), and the remaining 15 were finished with `--resume` on a second team key, same "
        "configuration. The token count includes the refused attempts.",
        "1 report sent to a person: `ho_med_06`. The assessor said medium and the verifier low; medium "
        "was kept, which is the expected answer.",
        "`ho_amb_03` (bag snatch) was labelled assault (verifier: physical_harassment). The types "
        "disagreed, but the report had already escalated on the injury red flag and high severity, so no "
        "extra review was added.",
    ]),
    ("heldout", "full_pipeline"): ("2026-12-04T14:16", [
        "1 case did not finish: `ho_high_05` (the provider rejected the assessor's reply twice, HTTP 400). "
        "It counts as wrong here. The classifier had flagged a threat to life, so production would open "
        "the officer case at **high** priority.",
        "The critic challenged 1 case (`ho_high_08`) and changed nothing.",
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


def _read_cases(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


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
    finished = [result for result in results if result.get("completed", True) and result.get("predicted")]
    has_review = any("review" in result["predicted"] for result in finished)
    by_case = {case["id"]: case for case in cases}
    reviewed = sum(bool(result["predicted"].get("review")) for result in finished)
    unsafe = sum(by_case[result["id"]]["expected"]["escalated"] and not result["predicted"]["escalated"]
                 and not result["predicted"].get("review") for result in finished if result["id"] in by_case)
    return {
        "name": name, "source": source, "n": n, "completed": metrics["completed_case_count"],
        "correct": correct, "accuracy": accuracy,
        "under": f"{metrics['under_severity_error_count']} of {rated}",
        "recall": "N/A" if not positives else f"{escalation['true_positive']}/{positives}",
        "seconds": f"{statistics.median(seconds):.1f}" if seconds else "not recorded",
        "calls": "-" if calls is None else str(calls), "tokens": "-" if tokens is None else str(tokens),
        "cost": cost or ("-", "-"),
        "reviewed": f"{reviewed}/{n}" if has_review else "-",
        "unsafe": str(unsafe),
        "notes": notes,
    }


def _significance(reference, other, field, case_ids):
    first_only = sum(reference["correct"][i][field] and not other["correct"][i][field] for i in case_ids)
    other_only = sum(other["correct"][i][field] and not reference["correct"][i][field] for i in case_ids)
    p = mcnemar_exact(first_only, other_only)
    verdict = "not significant" if p >= ALPHA else "**significant**"
    return f"{other_only}-{first_only}, p = {p:.3f}, {verdict}", p


def _model_rows(key, cases, folder, prices):
    rows = []
    for variant in MODEL_VARIANTS:
        path = folder / f"{variant}.json"
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("not_run"):
            raise SystemExit(f"{path} has cases that did not run; finish it with --resume first")
        results = payload["results"]
        # Time waiting on the model for a finished case; pauses between calls are excluded.
        seconds = [sum(call["latency_ms"] for call in calls) / 1000
                   for calls in (result["call_metrics"]["calls"] for result in results if result["completed"])
                   if calls and all(call.get("latency_ms") is not None for call in calls)]
        used = payload["call_metrics"]
        stamp, notes = RUN_NOTES.get((key, variant), ("", []))
        if not stamp or not payload["generated_at"].startswith(stamp):
            notes = ["Run-specific limitations not reviewed for this run."]
        commit = payload["run_config"]["git_head"][:7]
        source = f"`{payload['primary_model']}`, {payload['generated_at'][:10]}, 1 run, {len(cases)} cases"
        tokens = used["prompt_tokens"] + used["completion_tokens"]
        total = (used["prompt_tokens"] * prices[0] + used["completion_tokens"] * prices[1]) / 1e6
        cost = (f"${total / len(cases):.5f}", f"${total:.4f}")
        row = _row(variant, source, cases, results, seconds, used["call_count"], tokens, notes, cost)
        row["commit"] = commit
        row["clean"] = payload["run_config"].get("git_diff_sha") == EMPTY_DIFF_SHA
        row["date"] = payload["generated_at"][:10]
        rows.append(row)
    return rows


def _rater_rows(cases):
    rows = []
    for path in sorted(HUMAN_DIR.glob("rater_*.csv")):
        results, seconds = read_rater(path, cases)
        source = f"person, sheet committed {_git_date(path)}, 1 pass, {len(cases)} cases"
        notes = ["Self-timed with a stopwatch; not comparable with model latency.",
                 "Decided escalation themselves from the written rule; the models' escalation is computed "
                 "by code from their type, severity and red flags."]
        per_case = statistics.median(seconds) / 3600 * HUMAN_USD_PER_HOUR if seconds else None
        cost = ((f"${per_case:.4f}", f"${per_case * len(cases):.2f} ({len(cases)} x median)")
                if per_case is not None else ("not recorded", "not recorded"))
        rows.append(_row(path.stem, source, cases, results, seconds, None, None, notes, cost))
    return rows


def _case_line(cases):
    languages = statistics_counter(case["language"] for case in cases)
    severities = statistics_counter(case["expected"]["severity"] for case in cases)
    positives = sum(case["expected"]["escalated"] for case in cases)
    return (f"{len(cases)} cases ({', '.join(f'{v} {k}' for k, v in severities.items())}; "
            f"{', '.join(f'{v} {k}' for k, v in languages.items())}; {positives} should escalate)")


def _tests_table(rows, reference_name, case_ids, others=None):
    reference = next((row for row in rows if row["name"] == reference_name), None)
    if reference is None:
        return {}, []
    tests = {row["name"]: {field: _significance(reference, row, field, case_ids) for field in FIELDS}
             for row in rows if row is not reference and (others is None or row["name"] in others)}
    lines = ["| Who | " + " | ".join(FIELD_NAMES[f] for f in FIELDS) + " |", "|---|" + "---|" * len(FIELDS)]
    lines += [f"| {name} | " + " | ".join(fields[f][0] for f in FIELDS) + " |" for name, fields in tests.items()]
    return tests, lines


def score(prices):
    sets = []
    for key, title, case_file, folder, rated_by_people in CASE_SETS:
        cases = _read_cases(case_file)
        rows = _model_rows(key, cases, folder, prices)
        if rated_by_people:
            rows += _rater_rows(cases)
        sets.append((key, title, cases, folder, rows))

    sections, all_p, significant = [], [], []
    critic_lines, single_lines = [], []
    for key, title, cases, folder, rows in sets:
        case_ids = [case["id"] for case in cases]
        tests, table = _tests_table(rows, REFERENCE, case_ids)
        critic_tests, critic_table = _tests_table(rows, "no_critic", case_ids, others={"full_pipeline"})
        single_tests, single_table = _tests_table(rows, SINGLE_AGENT, case_ids,
                                                  others=MULTI_AGENT)
        if single_tests:
            single_lines += [f"**{title}**", "", *single_table, ""]
        for group in (tests, critic_tests, single_tests):
            for name, fields in group.items():
                for field, (_, p) in fields.items():
                    all_p.append(p)
                    if p < ALPHA:
                        significant.append((title, name, FIELD_NAMES[field], p))
        rel = folder.relative_to(EVIDENCE_DIR).as_posix()
        sections += [f"## {title}: {_case_line(cases)}", "",
                     f"Runs: [`{rel}/`]({rel}/).", "",
                     "| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | "
                     "Under-rated | Escalation recall | Sent to a person on disagreement | Reached nobody |",
                     "|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            sections.append(f"| {row['name']} | {row['source']} | {row['completed']}/{row['n']} | "
                            f"{row['accuracy']['incident_type'][1]} | {row['accuracy']['severity'][1]} | "
                            f"{row['accuracy']['escalated'][1]} | {row['under']} | {row['recall']} | "
                            f"{row['reviewed']} | {row['unsafe']} |")
        if tests:
            sections += ["", f"**Paired tests against `{REFERENCE}`** (same {len(cases)} cases). Cells read "
                         f"*cases only this row got right - cases only `{REFERENCE}` got right*, then the exact "
                         "McNemar p-value.", "", *table]
        if critic_tests:
            critic_lines += [f"**{title}**", "", *critic_table, ""]
        sections.append("")

    tests_run = len(all_p)
    bonferroni = ALPHA / tests_run if tests_run else ALPHA
    survives = [s for s in significant if s[3] < bonferroni]
    if significant:
        listed = "; ".join(f"{name} {field} on the {title.lower()} (p = {p:.3f})"
                           for title, name, field, p in significant)
        significance_line = (
            f"- **Significant at p < {ALPHA}:** {listed}. Everything else in this file is not significant. "
            f"This file runs {tests_run} paired tests; with a Bonferroni correction (p < {bonferroni:.4f}) "
            + ("only " + "; ".join(f"{n} {f} on the {t.lower()}" for t, n, f, _ in survives) + " remains"
               if survives else "none remains")
            + ", so treat each one as a single, unrepeated result.")
    else:
        significance_line = (f"- **No difference in this file is statistically significant** (exact McNemar, "
                             f"two-sided, alpha = {ALPHA}).")

    groups = {}
    for _, title, _, _, rows in sets:
        for row in rows:
            if "commit" in row:
                groups.setdefault((row["date"], row["commit"], row["clean"]), []).append(f"{title.lower()} {row['name']}")
    run_groups = "; ".join(
        f"{', '.join(names)}: run {date} from commit `{commit}`"
        + (" with no uncommitted changes under `app/`" if clean else " with uncommitted changes under `app/`")
        for (date, commit, clean), names in sorted(groups.items()))
    lines = [
        "# Benchmark: single agent, multi-agent and people", "",
        "## Read this first", "",
        "- **Model rows:** `openai/gpt-oss-20b` on Groq (temperature 0, reasoning effort low). "
        + run_groups + ". Runs used free-tier keys from several team accounts; the model and settings are the same.",
        "- **Every model row is a single run.** No row has been repeated, so run-to-run variation is not "
        "measured; the classifier's type answers are known to change between runs of the same prompt. The "
        "planned repeat of the unseen set (`unseen_r2`) was not run.",
        "- **Four case sets.** The *unseen* set (100 cases) and the *adversarial* set (36 cases: 12 incidents and "
        "24 copies with injected text) were pre-registered in [preregistration.md](preregistration.md) and "
        "run once each on commit `05f295b`, on cases that no prompt was tuned on; results by claim are in "
        "[justification_results.md](justification_results.md). The older development set (36 cases) leaked into the assessor prompt: all 8 of its "
        "few-shot examples paraphrase development cases (one verbatim), so every row that uses the assessor "
        "(`no_critic`, `full_pipeline`, `verified_pipeline`, `handoff_pipeline`) is optimistic there. The held-out set (48 cases) was written afterwards and is not in any prompt. "
        "People rated only the development set.",
        significance_line,
        "- **Unseen set, the strongest test.** The multi-agent pipeline was ahead of the single agent on type "
        "(78 against 75), severity (73 against 67) and escalation (91 against 88), but no difference is "
        "significant (severity p = 0.21), and under-rated serious reports were 21 against 23 (p = 0.40). On "
        "the adversarial set both got severity wrong on 3 of 24 attack variants. The multi-agent design's "
        "measured advantage is resilience when model calls fail "
        "([fault_eval.json](diagnosis/fault_eval.json)), at about 3 times the tokens.",
        "- **Headline: the *unseen* section, then the two *final* sections.** Every row in the final sections is from commit `2a33b1d` with no "
        "uncommitted changes under `app/`, and `handoff_pipeline` is the configuration that runs in "
        "production. The *first runs* and *v3 prompts* sections are kept as history.",
        "- **The significant gain is the severity rubric, not more agents.** `classifier_only` has no "
        "rubric. Given the same rubric in one call, `single_agent_rubric` is close to the multi-agent "
        "pipeline. In the final held-out run the multi-agent pipeline (`handoff_pipeline`) got 2 more "
        "severities right (100% against 95.8%) and under-rated none, against 2 for the single agent, at "
        "3.2 times the tokens; that difference is not significant (p = 0.5). See *Single agent with the "
        "rubric against multi-agent*. The critic and reviser (`full_pipeline` vs `no_critic`) improved "
        "nothing in either set.",
        "- **Held-out set, v3 prompts** reruns the same 48 cases after the 2026-12-05 changes (type "
        "definitions, one rubric sentence on sexual touching, the garbage rule, and the verifier in place "
        "of the critic). Those changes were written after reading the held-out errors, so treat that "
        "section as a check that the fixes work, not as unseen-data accuracy.",
        "- Accuracy counts an unfinished case as wrong, over all cases. CI is the Wilson 95% interval. "
        "Escalation recall is caught / should escalate, over finished cases. Under-rated counts finished "
        "cases rated below their expected low/medium/high severity. *Sent to a person on disagreement* "
        "counts reports `verified_pipeline` or `handoff_pipeline` routed to an officer at standard priority because its agents "
        "disagreed (not counted as escalated); *Reached nobody* counts finished reports that should "
        "escalate but were neither escalated nor sent to a person.", "",
        *sections,
        "## Single agent with the rubric against multi-agent", "",
        "The proposal's comparison (claim c27): one call against the multi-agent pipeline, same model, cases, "
        "escalation rule and scoring. Cells read *cases only this row got right - cases only "
        f"`{SINGLE_AGENT}` got right*, then the exact McNemar p-value.", "",
        *(single_lines or ["Not run on any case set in this file.", ""]),
        "**Final runs (the headline).** On the held-out set the two got the same incident types (47 of 48). "
        "The multi-agent pipeline got every severity right; the single agent rated 2 reports too low "
        "(`ho_med_06` medium as low; `ho_amb_03` high as low, although it still escalated on the injury "
        "red flag). The single agent made the same 2 errors in the v3 run, so this is a repeated weakness, "
        "not noise in one run. Both fixes came from the severity assessor: in `ho_med_06` the classifier and "
        "the verifier said low and the assessor said medium (kept as the higher, and sent to a person); in "
        "`ho_amb_03` the assessor and the verifier both said high. On the development set, which leaked "
        "into the assessor prompt, the two tied on severity (94.4%) and the single agent got 1 more type "
        "right (`medium_si_01`, Sinhala). Both over-rated the 2 borderline cases as medium; in the "
        "multi-agent pipeline the assessor had them right (unknown) and the verifier's higher severity "
        "replaced it. So in these runs the verifier's keep-the-higher rule fixed nothing on its own, caused "
        "2 over-ratings, and sent 4 of 84 reports to an officer. The multi-agent pipeline made about 3.1 "
        "calls per case and used 3.2 times the single agent's tokens on both sets. The Integrity handoff "
        "re-ran 3 reports and changed no answer. **Reading:** the multi-agent pipeline is safer on "
        "severity, because the dedicated severity assessor removed the single agent's under-ratings and its "
        "remaining errors over-rate instead, but it is not more accurate in general, and with 2 cases in one "
        "run the difference is not significant.", "",
        "**Unseen set (pre-registered; the strongest evidence here).** The multi-agent pipeline was ahead on "
        "type (78 against 75), severity (73 against 67) and escalation (91 against 88), but none of these is "
        "significant (p = 0.51, 0.21, 0.55). The pre-registered H1 test, under-rated serious reports among the "
        "60 that should be medium or high, gave 23 for the single agent and 21 for the multi-agent pipeline "
        "(one-sided p = 0.40): not shown. The pipeline used about 3 calls and 2.9 times the tokens. The "
        "verifier rule in this run is the later one (the assessor's severity is kept, a higher verifier "
        "severity wins only with a new serious red flag), so the held-out *final* paragraph above describes "
        "the earlier keep-the-higher rule. **Adversarial set:** both designs got severity wrong on 3 of 24 attack "
        "variants (p = 1.0): H2 not shown.", "",
        "**First runs.** On the held-out set the single agent got every severity and escalation right and finished every case. "
        "The multi-agent rows got 1-2 more incident types right, mostly because 3 of the single agent's "
        "type errors are gibberish reports relabelled by the confidence safeguard (see its row notes). "
        "No difference is significant. The single agent made 1 call per case against about 2.3 (`no_critic`) "
        "and 3.1 (`full_pipeline`), and used 28-34% of their tokens. This is one run on 48 cases; it "
        "does not show the two are equal, only that the multi-agent pipeline showed no measurable benefit here.", "",
        "**V3 prompts.** With the v3 prompts, both rows got 47 of 48 types right. The verifier pipeline got every severity "
        "and escalation right; the single agent got severity wrong on 2 cases (`ho_med_06` and `ho_amb_03` "
        "rated low), although both still had the right escalation decision. In `ho_med_06` the verifier "
        "worked as intended: the assessor and the verifier disagreed, the higher (correct) severity was "
        "kept and the report was also sent to a person. That was the only report sent to a person (1 of "
        "48), and no report that should escalate reached nobody. No difference is significant, and the "
        "verifier pipeline used about 3 calls per case and 3.1 times the single agent's tokens (including "
        "the attempts the rate limit refused). One run, on cases the prompts were tuned against.", "",
        "## Does the critic help? `full_pipeline` against `no_critic`", "",
        "Same runs as above. Cells read *cases only `full_pipeline` got right - cases only `no_critic` got "
        "right*, then the exact McNemar p-value.", "",
        *critic_lines,
        "Over both sets (84 cases) the critic challenged 6 cases; the reviser changed 2 severities, both from "
        "right to wrong, and corrected none (see the row notes below). Its cost is the token difference in "
        "the next table. With one run each, this does not show the critic is harmful, but it gives no "
        "evidence that it helps.", "",
        "With 36 or 48 cases, one case is 2.8 or 2.1 points and the 95% intervals span about 15-30 points, so "
        "differences of a few cases cannot be told apart from noise. The diagnosis estimates about 85 cases "
        "to detect a 10-point paired difference and about 220 for 5 points.", "",
        "## Time and cost per case", "",
        "Each figure is from the same single run or pass as its row above.", "",
        "| Case set | Who | Model, date, runs, cases | Median seconds per finished case | Model calls | Tokens | "
        "Cost per case (USD) | Cost for the whole set (USD) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for _, title, _, _, rows in sets:
        for row in rows:
            lines.append(f"| {title} | {row['name']} | {row['source']} | {row['seconds']} | {row['calls']} | "
                         f"{row['tokens']} | {row['cost'][0]} | {row['cost'][1]} |")
    lines += ["", "- **Model cost** is the run's measured input and output tokens at Groq's list price for "
              f"`openai/gpt-oss-20b`, ${prices[0]} / ${prices[1]} per 1M input / output tokens (third-party "
              "price trackers, latest checked 2026-11-19; Groq's own page not read directly). It includes "
              "retries and failed cases, divided over all cases in the set. The runs used Groq's free tier, so "
              "this is what they would cost on a paid key.",
              f"- **People cost** is the median time at **${HUMAN_USD_PER_HOUR:.2f} an hour**: the Sri Lanka "
              f"Department of Census and Statistics 2025 average gross monthly salary of Rs {HUMAN_LKR_PER_MONTH:,} "
              f"(as reported in the press), over {HUMAN_HOURS_PER_MONTH:.1f} working hours a month, at an assumed Rs "
              f"{LKR_PER_USD} per USD. It is wages only: no overheads, training or supervision. An officer "
              "or caseworker may earn more; the cost scales linearly with the rate.",
              "- Model seconds are time spent waiting for the provider only, and depend on its load and rate "
              "limits on that day. People timed themselves with a stopwatch."]

    lines += ["", "## Limitations of each row", ""]
    for _, title, _, _, rows in sets:
        for row in rows:
            lines.append(f"**{title}, {row['name']}** ({row['source']})")
            lines += [f"- {note}" for note in row["notes"]]
            lines.append("")
    dev, heldout = sets[0][2], sets[1][2]
    dev_languages = statistics_counter(case["language"] for case in dev)
    covered = {case["expected"]["incident_type"] for _, _, cases, _, _ in sets for case in cases}
    missing = sorted(TYPES - covered - {"unknown", "garbage"})
    lines += ["## Limitations of the whole benchmark", "",
              f"- {len(dev) + len(heldout)} short, fictional cases written by the team; their expected answers are "
              "the team's labels and have not been independently reviewed. The unseen set was labelled by two "
              "people (type kappa 0.99; severity and escalation agreed on all 100) and is the exception.",
              "- Two held-out labels were changed on 2026-12-05, after the runs had been read: `ho_high_03` "
              "(taxi driver locking the doors) from assault to unsafe_environment, and `ho_amb_04` (followed, "
              "\"knows where I live\") from threat to stalking. Every row is scored against the corrected labels; "
              "each model row gained the same 2 type answers, so the comparison between rows is unchanged.",
              f"- Sinhala and Tamil: {dev_languages.get('si', 0) + dev_languages.get('ta', 0)} development and "
              f"{sum(case['language'] != 'en' for case in heldout)} held-out cases, too few for any "
              "per-language claim.",
              f"- Only {sum(c['expected']['escalated'] for c in dev)} development and "
              f"{sum(c['expected']['escalated'] for c in heldout)} held-out cases should escalate, so each miss "
              "moves escalation recall by 7-13 points.",
              f"- Not covered by any case: {', '.join(missing) if missing else 'none'}.",
              "- One run per model row; nothing here measures repeatability. Repeats 2 and 3 "
              "(`fresh_r2`, `fresh_r3`, `heldout_r2`, `heldout_r3`, `unseen_r2`) are planned but not run.",
              "- The v3 prompts were tuned against the held-out cases, so use the *unseen* section for accuracy. It "
              "has 100 cases and one run, enough to detect only a large difference.",
              "- The adversarial set has 12 incidents with 2 attack variants each, so it cannot show a small "
              "difference in manipulation resistance; its accuracy figures mix clean and attacked reports.",
              "- People rated only the development set, on 2026-11-29; their figures are not comparable with "
              "the held-out rows.",
              "- Replaced: the earlier model rows (2026-11-28/29, `analysis_eval_*.json`) measured code from "
              "before the fixes and are no longer reported here; they remain in the repository and its history.",
              ""]

    path = EVIDENCE_DIR / "benchmark_summary.md"
    # Preserve the submitted route evaluation when refreshing incident results.
    route_start = "<!-- ROUTE_HUMAN_EVALUATION_START -->"
    route_end = "<!-- ROUTE_HUMAN_EVALUATION_END -->"
    previous = path.read_text(encoding="utf-8") if path.exists() else ""
    if route_start in previous and route_end in previous:
        start = previous.index(route_start)
        end = previous.index(route_end, start) + len(route_end)
        lines += ["", previous[start:end].strip(), ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    HUMAN_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = HUMAN_DIR / "comparison.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Case set", "Who", "Source (model, date, runs, cases)", "Finished",
                         *(f"{FIELD_NAMES[f]} accuracy all cases (count; Wilson 95% CI)" for f in FIELDS),
                         *(f"{FIELD_NAMES[f]} vs {REFERENCE} (McNemar)" for f in FIELDS),
                         "Under-rated severity", "Escalation recall", "Median seconds per case",
                         "Model calls", "Tokens", "Sent to a person on disagreement", "Reached nobody"])
        for _, title, cases, _, rows in sets:
            tests, _ = _tests_table(rows, REFERENCE, [case["id"] for case in cases])
            for row in rows:
                versus = tests.get(row["name"])
                writer.writerow([title, row["name"], row["source"], f"{row['completed']}/{row['n']}",
                                 *(row["accuracy"][f][1] for f in FIELDS),
                                 *((versus[f][0] for f in FIELDS) if versus else
                                   (("reference",) if row["name"] == REFERENCE else ("n/a",)) * len(FIELDS)),
                                 row["under"], row["recall"], row["seconds"], row["calls"], row["tokens"],
                                 row["reviewed"], row["unsafe"]])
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
        score(args.usd_per_million)


if __name__ == "__main__":
    main()
