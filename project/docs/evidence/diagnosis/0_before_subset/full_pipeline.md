# Incident Analysis Eval Variants

Cases per variant: 6

| Variant | Completed | Failed | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full_pipeline | 4 | 2 | 100.0% | 75.0% | 75.0% | 0 | 0.0% | N/A | 22 | 29687 |

## full_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 0 | 0 | 0 | 0 |
| medium | 0 | 3 | 1 | 0 |
| high | 0 | 0 | 0 | 0 |
| unknown | 0 | 0 | 0 | 0 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
