# Incident Analysis Eval Variants

Cases per variant: 2

| Variant | Completed | Failed | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full_pipeline | 2 | 0 | 100.0% | 100.0% | 100.0% | 0 | N/A | N/A | 6 | 6702 |

## full_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 0 | 0 | 0 | 0 |
| medium | 0 | 0 | 0 | 0 |
| high | 0 | 0 | 0 | 0 |
| unknown | 0 | 0 | 0 | 2 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
