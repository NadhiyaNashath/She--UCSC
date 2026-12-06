# Incident Analysis Eval Variants

Cases per variant: 100

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| handoff_pipeline | 98 | 2 | 2 (0/2) | 79.6% | 74.5% | 92.9% | 24 | 95.8% | 79.3% | 80.0% | 313 | 519772 |

## handoff_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 11 | 0 | 0 | 4 |
| medium | 9 | 16 | 1 | 4 |
| high | 1 | 4 | 22 | 2 |
| unknown | 0 | 0 | 0 | 24 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
