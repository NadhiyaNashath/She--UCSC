from scripts.run_eval import _metrics


def test_eval_metrics_exclude_failed_jobs_and_include_severity_and_escalation_counts():
    cases = [
        {
            "id": "high",
            "expected": {
                "incident_type": "assault",
                "severity": "high",
                "escalated": True,
            },
        },
        {
            "id": "failed",
            "expected": {
                "incident_type": "stalking",
                "severity": "medium",
                "escalated": True,
            },
        },
        {
            "id": "under",
            "expected": {
                "incident_type": "threat",
                "severity": "medium",
                "escalated": True,
            },
        },
    ]
    results = [
        {
            "id": "high",
            "completed": True,
            "predicted": {
                "incident_type": "assault",
                "severity": "high",
                "escalated": True,
            },
        },
        {
            "id": "failed",
            "completed": False,
            "predicted": None,
        },
        {
            "id": "under",
            "completed": True,
            "predicted": {
                "incident_type": "threat",
                "severity": "low",
                "escalated": False,
            },
        },
    ]

    metrics = _metrics(cases, results)
    assert metrics["completed_case_count"] == 2
    assert metrics["field_accuracy"]["incident_type"] == {
        "correct": 2,
        "total": 2,
        "accuracy": 1.0,
    }
    assert metrics["severity_confusion_matrix"]["high"]["high"] == 1
    assert metrics["severity_confusion_matrix"]["medium"]["low"] == 1
    assert metrics["under_severity_error_count"] == 1
    assert metrics["escalation"]["precision"] == 1.0
    assert metrics["escalation"]["recall"] == 0.5


def test_eval_metrics_report_human_review_cases_separately():
    cases = [
        {"id": "done", "expected": {"incident_type": "assault", "severity": "high", "escalated": True}},
        {"id": "urgent", "expected": {"incident_type": "threat", "severity": "high", "escalated": True}},
        {"id": "quiet", "expected": {"incident_type": "stalking", "severity": "medium", "escalated": True}},
        {"id": "calm", "expected": {"incident_type": "verbal_harassment", "severity": "low", "escalated": False}},
        {"id": "crashed", "expected": {"incident_type": "other", "severity": "low", "escalated": False}},
    ]
    results = [
        {"id": "done", "completed": True,
         "predicted": {"incident_type": "assault", "severity": "high", "escalated": True}},
        {"id": "urgent", "completed": False, "predicted": None, "human_review_priority": "high"},
        {"id": "quiet", "completed": False, "predicted": None, "human_review_priority": "standard"},
        {"id": "calm", "completed": False, "predicted": None, "human_review_priority": "standard"},
        # No officer case (for example, a non-pipeline variant): not human review.
        {"id": "crashed", "completed": False, "predicted": None},
    ]

    metrics = _metrics(cases, results)
    assert metrics["completed_case_count"] == 1
    assert metrics["field_accuracy"]["severity"]["total"] == 1
    assert metrics["human_review"] == {
        "count": 3,
        "high_priority": 1,
        "standard_priority": 2,
        "expected_escalated": 2,
        "expected_escalated_at_standard_priority": 1,
        "case_ids": ["urgent", "quiet", "calm"],
    }
    with_human = metrics["escalation_including_human_review"]
    assert with_human["case_count"] == 4
    assert (with_human["true_positive"], with_human["false_positive"], with_human["false_negative"]) == (3, 1, 0)
    assert with_human["recall"] == 1.0 and with_human["precision"] == 0.75


def test_eval_metrics_handle_no_cases():
    metrics = _metrics([], [])
    assert metrics["completed_case_count"] == 0
    assert metrics["human_review"]["count"] == 0
    assert metrics["escalation_including_human_review"]["recall"] is None


def test_rate_limited_failures_are_not_counted_as_human_review():
    cases = [{"id": "limited", "expected": {"incident_type": "other", "severity": "high", "escalated": True}}]
    results = [{"id": "limited", "completed": False, "predicted": None,
                "human_review_priority": "standard",
                "failure_reason_codes": ["ANALYSIS_FAILED", "RATE_LIMITED"]}]
    metrics = _metrics(cases, results)
    assert metrics["human_review"]["count"] == 0
    assert metrics["escalation_including_human_review"]["case_count"] == 0


def test_eval_metrics_count_verifier_reviews_and_reports_that_reached_nobody():
    def case(case_id, escalated):
        return {"id": case_id, "expected": {"incident_type": "assault", "severity": "high" if escalated else "low",
                                            "escalated": escalated}}

    def result(case_id, escalated, review):
        return {"id": case_id, "completed": True, "predicted": {
            "incident_type": "assault", "severity": "high" if escalated else "low",
            "escalated": escalated, "review": review}}

    cases = [case("caught", True), case("reviewed", True), case("missed", True), case("extra_review", False)]
    results = [result("caught", True, False), result("reviewed", False, True),
               result("missed", False, False), result("extra_review", False, True)]

    verifier = _metrics(cases, results)["verifier"]
    assert verifier["review_count"] == 2
    assert verifier["review_case_ids"] == ["reviewed", "extra_review"]
    assert verifier["unsafe_miss_count"] == 1


def test_eval_metrics_count_handoff_revisions():
    def case(case_id):
        return {"id": case_id, "expected": {"incident_type": "unknown", "severity": "unknown", "escalated": False}}

    def result(case_id, revised, first, final, still=False):
        return {"id": case_id, "completed": True,
                "predicted": {"incident_type": "unknown", "severity": "unknown", "escalated": False},
                "handoff": {"reanalysis_requested": revised or still, "revised": revised,
                            "still_disagrees_after_revision": still,
                            "first_missing_details": first, "final_missing_details": final}}

    cases = [case("plain"), case("answered"), case("unanswered")]
    results = [result("plain", False, [], []), result("answered", True, [], ["time"]),
               result("unanswered", True, [], [], still=True)]
    handoff = _metrics(cases, results)["handoff"]
    assert handoff["revised"] == 2 and handoff["revised_case_ids"] == ["answered", "unanswered"]
    assert handoff["still_disagrees_after_revision"] == 1 and handoff["missing_details_changed"] == 1


def test_eval_metrics_have_no_handoff_section_without_the_handoff_run():
    from scripts.run_eval import _metrics as metrics
    cases = [{"id": "a", "expected": {"incident_type": "x", "severity": "low", "escalated": False}}]
    results = [{"id": "a", "completed": True,
                "predicted": {"incident_type": "x", "severity": "low", "escalated": False}}]
    assert metrics(cases, results)["handoff"] is None
