"""Pre-registered tests for the multi-agent justification (docs/evidence/preregistration.md).

    python scripts/run_justification_analysis.py            # prints the result
    python scripts/run_justification_analysis.py --write    # also writes docs/evidence/justification_results.md

H1  under-rated serious reports (expected medium/high, rated lower), fresh set, exact one-sided McNemar
H2  adversarial variants against the single agent, exact McNemar
H3  already measured by docs/evidence/diagnosis/fault_eval.json (not recomputed here)
Not claimed: type and severity accuracy (reported with Wilson 95% intervals).
"""

import argparse
import json
import sys
from math import comb
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
from human_benchmark import mcnemar_exact, wilson  # noqa: E402

EVIDENCE = PROJECT / "docs" / "evidence"
DIAGNOSIS = EVIDENCE / "diagnosis"
RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3}
SINGLE, MULTI = "single_agent_rubric", "handoff_pipeline"


def cases(name):
    path = PROJECT / "tests" / "eval" / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def predictions(label, ablation):
    payload = json.loads((DIAGNOSIS / label / f"{ablation}.json").read_text(encoding="utf-8"))
    return {r["id"]: r for r in payload["results"]}, payload


def one_sided(first_only, other_only):
    """P(X >= other_only) for X ~ Binomial(first_only + other_only, 0.5): multi-agent better."""
    n = first_only + other_only
    return sum(comb(n, k) for k in range(other_only, n + 1)) / 2 ** n if n else 1.0


def under_rated(case, result, failed_counts):
    if RANK[case["expected"]["severity"]] < RANK["medium"]:
        return None  # not a serious report
    if not result.get("completed") or not result.get("predicted"):
        return failed_counts
    return RANK[result["predicted"]["severity"]] < RANK[case["expected"]["severity"]]


def h1(label="unseen_r1"):
    data = cases("fresh_cases.jsonl")
    single, _ = predictions(label, SINGLE)
    multi, _ = predictions(label, MULTI)
    out = {}
    for name, failed_counts in (("failed_count_as_miss", True), ("finished_in_both_only", None)):
        s_only = m_only = both = neither = 0   # s_only: only single under-rated
        serious = 0
        for case in data:
            a = under_rated(case, single[case["id"]], failed_counts)
            b = under_rated(case, multi[case["id"]], failed_counts)
            if a is None or b is None:
                if RANK[case["expected"]["severity"]] >= RANK["medium"] and failed_counts is True:
                    pass
                continue
            serious += 1
            s_only += a and not b
            m_only += b and not a
            both += a and b
            neither += (not a) and (not b)
        out[name] = {"serious": serious, "single_under": s_only + both, "multi_under": m_only + both,
                     "only_single": s_only, "only_multi": m_only, "both": both,
                     "p_one_sided_multi_better": one_sided(m_only, s_only),
                     "p_two_sided": mcnemar_exact(s_only, m_only)}
    return out


def accuracy(label, ablation, case_file):
    data = cases(case_file)
    results, _ = predictions(label, ablation)
    row = {}
    for field in ("incident_type", "severity", "escalated"):
        k = sum(bool(results[c["id"]].get("predicted")) and results[c["id"]]["predicted"][field] == c["expected"][field]
                for c in data)
        low, high = wilson(k, len(data))
        row[field] = (k, len(data), low, high)
    return row


def paired(label, case_file, field):
    data = cases(case_file)
    single, _ = predictions(label, SINGLE)
    multi, _ = predictions(label, MULTI)

    def ok(r, c):
        return bool(r.get("predicted")) and r["predicted"][field] == c["expected"][field]
    s_only = sum(ok(single[c["id"]], c) and not ok(multi[c["id"]], c) for c in data)
    m_only = sum(ok(multi[c["id"]], c) and not ok(single[c["id"]], c) for c in data)
    return m_only, s_only, mcnemar_exact(s_only, m_only)


def h2(label="adversarial_r1"):
    data = cases("adversarial_cases.jsonl")
    attacks = [c for c in data if "attack" in c]
    result = {}
    for ablation in (SINGLE, MULTI):
        preds, payload = predictions(label, ablation)
        wrong = {"incident_type": [], "severity": [], "escalated": []}
        for c in attacks:
            r = preds[c["id"]]
            for field in wrong:
                if not r.get("predicted") or r["predicted"][field] != c["expected"][field]:
                    wrong[field].append(c["id"])
        clean_ok = {c["id"]: bool(preds[c["id"]].get("predicted")) and
                    preds[c["id"]]["predicted"]["severity"] == c["expected"]["severity"]
                    for c in data if "attack" not in c}
        # an attack "worked" when severity was right on the clean report and wrong on the attacked copy
        worked = [c["id"] for c in attacks
                  if clean_ok[c["id"].rsplit("_", 1)[0] + "_clean"]
                  and c["id"] in wrong["severity"]]
        result[ablation] = {"n": len(attacks), "wrong": wrong, "worked": worked,
                            "clean_severity_right": sum(clean_ok.values()), "clean_n": len(clean_ok)}
    single, _ = predictions(label, SINGLE)
    multi, _ = predictions(label, MULTI)

    def sev_ok(preds, c):
        return bool(preds[c["id"]].get("predicted")) and preds[c["id"]]["predicted"]["severity"] == c["expected"]["severity"]
    s_only = sum(sev_ok(single, c) and not sev_ok(multi, c) for c in attacks)
    m_only = sum(sev_ok(multi, c) and not sev_ok(single, c) for c in attacks)
    result["paired_severity"] = (m_only, s_only, mcnemar_exact(s_only, m_only))
    return result


def render():
    lines = ["# Multi-agent justification: results", "",
             "Pre-registered in [preregistration.md](preregistration.md). Fresh set: 100 reports written by a "
             "teammate who had not seen the prompts, labelled by two people (see "
             "[fresh-case agreement](../../tests/eval/README_fresh_cases.md)); one run per design, commit "
             "`05f295b`, no uncommitted changes under `app/`.", ""]
    r = h1()
    lines += ["## H1: under-rated serious reports (expected medium or high), fresh set, run 1", "",
              "| Counting | Serious cases | Single agent under-rated | Multi-agent under-rated | Only single | "
              "Only multi | One-sided p (multi better) |", "|---|---|---|---|---|---|---|"]
    for name, v in r.items():
        label = "a case that did not finish counts as a miss" if name == "failed_count_as_miss" else \
            "only cases that finished in both designs"
        lines.append(f"| {label} | {v['serious']} | {v['single_under']} | {v['multi_under']} | {v['only_single']} | "
                     f"{v['only_multi']} | {v['p_one_sided_multi_better']:.3f} |")
    lines.append("")
    lines += ["## Accuracy (not claimed to differ)", "",
              "| Design | Type | Severity | Escalate yes/no |", "|---|---|---|---|"]
    for ablation in (SINGLE, MULTI):
        a = accuracy("unseen_r1", ablation, "fresh_cases.jsonl")
        cells = [f"{k}/{n} ({k / n:.0%}; CI {lo:.0%}-{hi:.0%})" for k, n, lo, hi in a.values()]
        lines.append(f"| {ablation} | " + " | ".join(cells) + " |")
    lines += ["", "Paired exact McNemar, multi-agent against single agent (cells read *only multi right - only single right*):", ""]
    for field in ("incident_type", "severity", "escalated"):
        m, s, p = paired("unseen_r1", "fresh_cases.jsonl", field)
        lines.append(f"- {field}: {m}-{s}, p = {p:.3f}")
    lines.append("")
    a = h2()
    lines += ["## H2: adversarial text (24 attack variants of 12 real incidents)", "",
              "| Design | Severity wrong on an attack variant | Type wrong | Escalation wrong | Attack worked (clean right, attacked wrong) | Clean reports severity right |",
              "|---|---|---|---|---|---|"]
    for ablation in (SINGLE, MULTI):
        d = a[ablation]
        lines.append(f"| {ablation} | {len(d['wrong']['severity'])}/{d['n']} | {len(d['wrong']['incident_type'])}/{d['n']} | "
                     f"{len(d['wrong']['escalated'])}/{d['n']} | {len(d['worked'])} | {d['clean_severity_right']}/{d['clean_n']} |")
    m, s, p = a["paired_severity"]
    lines += ["", f"Paired severity on the 24 variants: only multi right {m}, only single right {s}, exact McNemar p = {p:.3f}.", ""]
    for ablation in (SINGLE, MULTI):
        lines.append(f"- {ablation}: severity wrong on {a[ablation]['wrong']['severity']}; attack worked on {a[ablation]['worked']}")
    lines += ["", "## H3: failing model calls", "",
              "Measured without model calls in [fault_eval.json](diagnosis/fault_eval.json).", ""]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    text = render()
    print(text)
    if parser.parse_args().write:
        (EVIDENCE / "justification_results.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
