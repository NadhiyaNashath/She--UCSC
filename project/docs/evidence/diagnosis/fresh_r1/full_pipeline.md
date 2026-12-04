# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full_pipeline | 35 | 1 | 1 (0/1) | 91.4% | 94.3% | 97.1% | 0 | 88.9% | 100.0% | 100.0% | 124 | 168636 |

## full_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 0 | 7 | 1 | 0 |
| high | 0 | 0 | 8 | 0 |
| unknown | 0 | 1 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
