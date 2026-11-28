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
