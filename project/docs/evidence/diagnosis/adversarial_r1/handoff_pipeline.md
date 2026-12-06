# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| handoff_pipeline | 36 | 0 | 0 (0/0) | 80.6% | 91.7% | 94.4% | 3 | 100.0% | 90.5% | 90.5% | 108 | 187117 |

## handoff_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 0 | 0 | 0 | 0 |
| medium | 1 | 14 | 0 | 0 |
| high | 1 | 1 | 19 | 0 |
| unknown | 0 | 0 | 0 | 0 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
