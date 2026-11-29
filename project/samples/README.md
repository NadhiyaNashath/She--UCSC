# Input and output samples

Each folder holds what went into one part of SafeStep and what the code returned. All inputs are **fictional**. The outputs were not edited by hand.

| Folder | Input | Output | Uses a model |
|---|---|---|---|
| [`redaction/`](redaction) | Text with a phone number, email and ID number | Redacted text. Pattern step only; names and addresses are removed in a later model step | No |
| [`hotspots/`](hotspots) | Fictional reports at about 1 km precision, and the request | Reported areas | No |
| [`reports/`](reports) | A report | Type, severity, escalation, each agent's contribution, calls and tokens. `expected_by_the_team` is there for comparison | Yes |
| [`route-walk/`](route-walk) | A walking request | Routes, advice, and the messages between the Route Risk and Integrity agents (`agent-trace.json`) | Yes |
| [`route-drive/`](route-drive) | A driving request | The same | Yes |

The report samples come from the saved [evaluation run](../docs/evidence/analysis_eval_full_pipeline.json), including one case that did not finish. In the app, a report whose analysis fails goes to an officer.

## Reading the route samples

Both show the Integrity agent rejecting Route Risk's draft and asking for a revision. In both, the final advice is the rule-written fallback (`"source": "template"`), because the AI provider refused calls or the drafts failed the check. **Neither shows AI-written advice being approved.**

In the traces, the `STUB:` dispatch lines and `"stub": true` are fixed labels left in the trace code. The drafts and verdicts beside them are what the agents returned.

## Make them again

From `project/`:

```sh
.venv/bin/python scripts/generate_samples.py redaction
.venv/bin/python scripts/generate_samples.py hotspots
.venv/bin/python scripts/generate_samples.py reports   # reads the saved evaluation run
.venv/bin/python scripts/generate_samples.py route     # needs GROQ_API_KEY; about 5 calls, written to samples/route/
```

On Windows use `.\.venv\Scripts\python.exe`. The script uses the fictional map data and keeps journeys in memory, so it does not touch the database. Model outputs and routes can differ from run to run.
