# Incident Analysis Eval Variants

Cases per variant: 100

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single_agent_rubric | 93 | 7 | 0 (0/0) | 80.6% | 72.0% | 94.6% | 25 | 96.0% | 85.7% | 85.7% | 109 | 181117 |

## single_agent_rubric severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 11 | 0 | 0 | 4 |
| medium | 14 | 12 | 1 | 3 |
| high | 1 | 1 | 24 | 2 |
| unknown | 0 | 0 | 0 | 20 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
