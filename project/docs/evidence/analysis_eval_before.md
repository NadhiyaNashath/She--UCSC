# Incident Analysis Eval (before)

Cases: 36  
Model: `openai/gpt-oss-20b`  
Failed jobs: 14

| Field | Correct | Total | Accuracy |
|---|---:|---:|---:|
| incident_type | 22 | 36 | 61.1% |
| severity | 18 | 36 | 50.0% |
| escalated | 18 | 36 | 50.0% |

## Severity confusion matrix

| Expected \\ Predicted | Low | Medium | High | Unknown | Unavailable |
|---|---:|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 | 0 |
| medium | 4 | 2 | 0 | 0 | 2 |
| high | 0 | 0 | 5 | 0 | 3 |
| unknown | 0 | 0 | 0 | 3 | 9 |

Under-severity errors: **9**

| Escalation metric | Value |
|---|---:|
| Precision | 55.6% |
| Recall | 62.5% |
