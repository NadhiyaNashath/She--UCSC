"""The fresh-case checker: format problems and label agreement."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_fresh_cases as checker  # noqa: E402


def case(case_id, incident_type="stalking", severity="medium", escalated=False, **extra):
    return {"id": case_id, "language": "en", "text": "A fictional report.",
            "expected": {"incident_type": incident_type, "severity": severity, "escalated": escalated}, **extra}


def test_valid_cases_have_no_problems():
    assert checker.problems([case("a"), case("b", "garbage", "unknown")]) == []


def test_format_problems_are_reported():
    found = checker.problems([case("a"), case("a"), case("b", "garbage", "low"), case("c", severity="high"),
                              {**case("d"), "language": "fr"}, case("e", "fight")])
    assert "a: duplicate id" in found
    assert "b: garbage must have severity unknown" in found
    assert "c: high severity must be escalated" in found
    assert any(line.startswith("d: language") for line in found)
    assert "e: unknown incident_type 'fight'" in found


def test_kappa_is_one_for_perfect_agreement_and_zero_at_chance():
    assert checker.kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1
    assert checker.kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == 0
    assert checker.kappa([], []) is None


def test_sheet_hides_labels_and_agree_lists_disagreements(tmp_path, capsys):
    cases = tmp_path / "fresh_cases.jsonl"
    cases.write_text("\n".join(json.dumps(c) for c in (case("a"), case("b", "threat", "high", True))),
                     encoding="utf-8")
    assert checker.sheet(cases) == 0
    sheet = tmp_path / "fresh_labels_2.csv"
    with sheet.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert all(row["incident_type"] == row["severity"] == row["escalated"] == "" for row in rows)

    rows[0].update(incident_type="stalking", severity="medium", escalated="false")
    rows[1].update(incident_type="assault", severity="high", escalated="true")
    with sheet.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    checker.agree(cases, sheet)
    out = capsys.readouterr().out
    assert "severity: 2/2 agree" in out
    assert "b: incident_type: threat | assault" in out
