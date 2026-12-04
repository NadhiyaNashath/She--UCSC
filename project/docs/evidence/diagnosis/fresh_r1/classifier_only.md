# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| classifier_only | 36 | 0 | 0 (0/0) | 94.4% | 83.3% | 97.2% | 4 | 88.9% | 100.0% | 100.0% | 36 | 30248 |

## classifier_only severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 4 | 4 | 0 | 0 |
| high | 0 | 0 | 8 | 0 |
| unknown | 2 | 0 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
