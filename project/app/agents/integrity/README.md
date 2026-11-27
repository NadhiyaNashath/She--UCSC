# Integrity: possible duplicates only

This first implementation checks normalized exact text matches. It does not
implement spam detection, identifying-detail checks, missing-information checks,
semantic similarity, translation, route audits, or final acceptance/rejection.
No other agent, orchestrator rule, shared schema, API, or UI is changed.

## How it works

1. `history.py` reads the current active report and at most 500 previous active
   reports in the same country and region from the existing `reports` table.
   It uses the existing backend-only Supabase client. It selects redacted source
   text and incident metadata, never account identity, private ownership, raw
   coordinates, or joins. It performs no writes and keeps no report cache.
2. `duplicates.py` normalizes Unicode canonical equivalents, capitalization,
   and whitespace. It preserves punctuation and wording, including negation.
3. The checker ignores the current report, repeated candidate IDs, withdrawn
   reports, foreign scopes, and later submissions when received times are known.
4. Matching text is flagged only when comparable known metadata agrees: the
   same coarse grid/district, and incident instants within 24 hours by default.
   Date-only evidence allows neighbouring dates to cover midnight boundaries.
   Missing metadata or different location precision is labelled unavailable;
   it is never invented. Submission time is not used as incident time.
5. `IntegrityAgent.run()` returns the existing `IntegrityOutput`, using a fixed
   reason code. `request_reanalysis` remains false: this does not call or change
   Incident Analysis. Overall `passed` stays false because the rest of the
   integrity audit is not implemented. The CaseRecord decision is not changed.

The time window is an adjustable first-version heuristic, not a calibrated
probability. Cross-language paraphrases and changes in punctuation are outside
this version. Identical reports can be independent accounts of the same event;
a flag is a request for review, never proof of fraud or an instruction to delete,
merge, reject, or down-rank a report.

## Results

`agent.check_duplicates(case_record)` returns the integrity-local typed result:
status, candidate count, truncation indicator, and possible matches with opaque
report IDs and the time/location comparison precision. It returns no narratives
or account identity. These IDs are internal review references, not a public list
of other people's reports.

The existing shared message schema is unchanged. `run()` emits only one fixed
reason code, so report text and provider diagnostics are never put in messages
or traces by this check:

| Reason | Meaning |
| --- | --- |
| `POSSIBLE_DUPLICATE` | At least one relevant normalized exact match |
| `NO_DUPLICATE_IN_CANDIDATES` | No match among the supplied bounded candidates |
| `DUPLICATE_CHECK_NOT_RUN` | Current report/history not available, or loader disabled |
| `DUPLICATE_TEXT_UNAVAILABLE` | Empty, punctuation-only, or placeholder-only text |
| `DUPLICATE_CHECK_UNAVAILABLE` | Invalid scope, stale case text, configuration or lookup failure |

No match does not establish uniqueness across the whole database. When a search
has more than 500 eligible candidates, its truncation is explicitly disclosed in
the local result. Non-UUID scaffold report IDs do not trigger a database lookup.
The shared scaffold's stub marker stays unchanged for compatibility; the overall
integrity audit is still incomplete even though this duplicate check runs.

## Try the checker without a database

```python
from app.agents.integrity.duplicates import (
    DuplicateContext, DuplicateReport, find_possible_duplicates,
)

current = DuplicateReport(
    id="report-current", country="lk", region="western",
    redacted_text="Someone followed me near a fictional bus stop.",
)
previous = DuplicateReport(
    id="report-previous", country="lk", region="western",
    redacted_text="  SOMEONE  followed me near a fictional bus stop.  ",
)
result = find_possible_duplicates(
    DuplicateContext(current=current, previous_reports=(previous,)),
)
assert result.possible_duplicate
assert result.matches[0].report_id == "report-previous"
```

A background worker can call `IntegrityAgent()` with the normal backend Supabase
configuration, or inject `history_loader=...` returning a `DuplicateContext` for
isolated use. A supplied context must match the case report's ID, scope and text.
The worker/orchestrator integration remains its owner's responsibility; no new
agent invocation is added to the report API here.

The loader converts complete local incident times using the system timezone
database. If it is missing (possible on Windows), the timezone is unknown, or
the local time is ambiguous, date-only evidence is used instead. Exact aware
incident timestamps can also be supplied directly in an injected context.

Run the focused tests from `project/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_duplicates.py tests/test_integrity_duplicate_agent.py tests/test_integrity_duplicate_history.py -q
```
