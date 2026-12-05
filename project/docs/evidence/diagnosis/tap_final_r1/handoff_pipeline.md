# Incident Analysis Eval Variants

Cases per variant: 12

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| handoff_pipeline | 12 | 0 | 0 (0/0) | 100.0% | 100.0% | 100.0% | 0 | 100.0% | 100.0% | 100.0% | 36 | 59096 |

## handoff_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 4 | 0 | 0 | 0 |
| medium | 0 | 3 | 0 | 0 |
| high | 0 | 0 | 3 | 0 |
| unknown | 0 | 0 | 0 | 2 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
