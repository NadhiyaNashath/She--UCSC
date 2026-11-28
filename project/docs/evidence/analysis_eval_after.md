# Incident Analysis Eval (after)

Cases: 36  
Model: `openai/gpt-oss-20b`  
Failed jobs: 33

| Field | Correct | Total | Accuracy |
|---|---:|---:|---:|
| incident_type | 3 | 36 | 8.3% |
| severity | 3 | 36 | 8.3% |
| escalated | 3 | 36 | 8.3% |

## Severity confusion matrix

| Expected \\ Predicted | Low | Medium | High | Unknown | Unavailable |
|---|---:|---:|---:|---:|---:|
| low | 3 | 0 | 0 | 0 | 5 |
| medium | 0 | 0 | 0 | 0 | 8 |
| high | 0 | 0 | 0 | 0 | 8 |
| unknown | 0 | 0 | 0 | 0 | 12 |

Under-severity errors: **21**

| Escalation metric | Value |
|---|---:|
| Precision | 0.0% |
| Recall | 0.0% |
