# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no_critic | 35 | 1 | 1 (0/1) | 94.3% | 100.0% | 97.1% | 0 | 87.5% | 100.0% | 100.0% | 92 | 128736 |

## no_critic severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 0 | 8 | 0 | 0 |
| high | 0 | 0 | 7 | 0 |
| unknown | 0 | 0 | 0 | 12 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
