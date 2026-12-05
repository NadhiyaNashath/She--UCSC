# Incident Analysis Eval Variants

Cases per variant: 48

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| classifier_only | 48 | 0 | 0 (0/0) | 97.9% | 77.1% | 97.9% | 11 | 100.0% | 92.9% | 92.9% | 48 | 57952 |

## classifier_only severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 10 | 0 | 0 | 0 |
| medium | 8 | 6 | 0 | 0 |
| high | 2 | 1 | 11 | 0 |
| unknown | 0 | 0 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
