# Incident Analysis Eval Variants

Cases per variant: 48

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| classifier_only | 48 | 0 | 0 (0/0) | 87.5% | 81.2% | 97.9% | 9 | 100.0% | 92.9% | 92.9% | 48 | 40645 |

## classifier_only severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 10 | 0 | 0 | 0 |
| medium | 5 | 9 | 0 | 0 |
| high | 1 | 3 | 10 | 0 |
| unknown | 0 | 0 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
