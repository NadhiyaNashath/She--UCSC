Implemented in `app/agents/integrity/node.py`. It wraps the
existing `IntegrityAgent.assess_report(case, completed_retries=...)` checks.
It does not implement or activate the live report graph, rerun the analyst,
choose the final report decision, or write authority cases.

## Connect the node

```python
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.node import build_report_integrity_node

agent = IntegrityAgent()
parallel_checks = build_report_integrity_node(agent, compare_analysis=False)
compare_analysis = build_report_integrity_node(agent)
```

Use `parallel_checks` for your `integrity` branch alongside Nadhiya's analysis
node. It does not flag a missing analysis while that analysis is still running.

The state needs these fields:

- `case`: the shared `CaseRecord`; use the actual report UUID for `case.id`.
- `messages`: a list of `AgentMessage` with an additive reducer.
- `completed_retries`: initially 0, incremented by your revision node.
- `report_integrity_decision`: the returned typed assessment.
- `report_integrity_snapshot`: the returned report fingerprint.

The node returns `messages`, `report_integrity_decision` and
`report_integrity_snapshot`. Its message content includes `passed`,
`evidence_quality`, `request_reanalysis`, `reason` and `reasons`.
Every invocation already goes through `trace.run_agent`. Your orchestrator
must still apply each new message using `apply_message` and persist the trace.

## After the parallel join

1. Merge and apply the analysis and Integrity messages to the case.
2. Call `compare_analysis` with the merged case and the two returned Integrity
   cache fields. This compares the analysis with the existing findings without
   rerunning the tools.
3. Apply that comparison message. Copy its `evidence_quality` into the case.
4. If `case.integrity.request_reanalysis` and `can_revise(completed_retries)`
   are true, send the Integrity reason codes to Nadhiya's node and increment
   the counter. Otherwise proceed to your decision node.
5. For `reaudit`, call `compare_analysis` with the revised analysis and the same
   Integrity cache fields. An unresolved disagreement still returns
   `request_reanalysis=True`; your graph owns the one-revision limit.
6. Use `rules.decide_report` and your existing escalation persistence. Its
   current evidence-quality input accepts only `sufficient` or `insufficient`;
   treat the node's `limited` coverage as `insufficient` for that decision.

A reanalysis request is generated for an absent, blank or placeholder analysis
summary; high severity with confirmed missing information; or a lower-severity
analysis that fails to acknowledge confirmed missing information. Unknown
metadata alone is not treated as confirmed missing information. Reanalysis
must not invent missing incident facts or delay urgent escalation.

`passed` means these checks allow processing to continue. Evidence quality
means completeness of the available checks, not proof that an incident is true.
Duplicate/spam/privacy flags prevent a pass but do not prove a report is false.

## Reuse submission checks

If submission processing already produced an `IntegrityDecision`, supply it
with `report_integrity_snapshot`, calculated using `report_snapshot(case)` at
check time. Do not label unrelated findings as that decision. Standalone
redaction/spam/duplicate results are not a full combined assessment.

If the combined result is unavailable, the initial node calls `assess_report`
once. Assessment and reaudit then reuse its result. Cached findings for a
changed report or different jurisdiction are rejected.

## Keep the Integrity worker as a backup sweep

Migration `018_report_graph_integrity.sql` supplies the graph-completion marker
and makes the existing claim RPC skip reports already checked by the graph.
It gives new reports a five-minute head start and avoids recent pending
analyses. `process_next_report` remains the existing leased duplicate/spam
sweep for missed reports; it is not the normal graph node.

After you save the matching analysis generation successfully, record the
Integrity result for every processed report, not just escalated reports:

```python
import asyncio
from app.agents.integrity.jobs import record_graph_check

recorded = await asyncio.to_thread(
    record_graph_check,
    final_integrity_message,
    state["report_integrity_decision"],
    generation_token,
)
```

This helper stores only fixed result metadata and review flags. It does not
write report analysis or authority cases. A stale generation or withdrawn
report returns False. A save failure raises a fixed error; preserve the
queued job for backup recovery. Do not mark a graph run complete if its
analysis persistence failed.

The migration preserves duplicate/spam flags, invalidates competing sweep
leases, resets the marker on a new analysis generation and clears it on
withdrawal. Apply it after migration 017. The backup-only behavior requires
both the migration and your call to `record_graph_check`.

## Checks and manual demo

From `project/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_report_integrity_node.py tests/test_integrity_jobs.py tests/test_integrity_decision_agent.py -q
.\.venv\Scripts\python.exe -m scripts.demo_report_integrity
```

`tests/report_graph_integrity_smoke.sql` is a rollback-only persistence smoke
test for a disposable database with workers stopped. PostgreSQL verification
is still required; no migration was applied by this task.

Your remaining work is the graph sequence, parallel join, revision routing,
final decision, authority-case writer, live worker entry point and trace
persistence. The existing graph and live entry point were left unchanged.
