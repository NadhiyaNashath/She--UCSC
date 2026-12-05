# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single_agent_rubric | 36 | 0 | 0 (0/0) | 97.2% | 94.4% | 100.0% | 0 | 100.0% | 100.0% | 100.0% | 36 | 55908 |

## single_agent_rubric severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 0 | 8 | 0 | 0 |
| high | 0 | 0 | 8 | 0 |
| unknown | 0 | 2 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
