# Incident Analysis Eval Variants

Cases per variant: 48

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| full_pipeline | 47 | 1 | 1 (1/0) | 85.1% | 97.9% | 100.0% | 1 | 100.0% | 100.0% | 100.0% | 151 | 207054 |

## full_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 10 | 0 | 0 | 0 |
| medium | 0 | 14 | 0 | 0 |
| high | 0 | 1 | 12 | 0 |
| unknown | 0 | 0 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
