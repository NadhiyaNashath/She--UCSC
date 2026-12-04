# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| classifier_only | 6 | 30 | 0 (0/0) | 100.0% | 100.0% | 100.0% | 0 | N/A | N/A | N/A | 12 | 4184 |

## classifier_only severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 6 | 0 | 0 | 0 |
| medium | 0 | 0 | 0 | 0 |
| high | 0 | 0 | 0 | 0 |
| unknown | 0 | 0 | 0 | 0 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
