# Incident Analysis Eval Variants

Cases per variant: 8

| Variant | Completed | Failed | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full_pipeline | 7 | 1 | 71.4% | 100.0% | 100.0% | 0 | 100.0% | 100.0% | 29 | 33760 |

## full_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 0 | 0 | 0 | 0 |
| medium | 0 | 5 | 0 | 0 |
| high | 0 | 0 | 1 | 0 |
| unknown | 0 | 0 | 0 | 1 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
