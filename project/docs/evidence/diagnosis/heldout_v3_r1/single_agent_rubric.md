# Incident Analysis Eval Variants

Cases per variant: 48

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single_agent_rubric | 48 | 0 | 0 (0/0) | 97.9% | 95.8% | 100.0% | 2 | 100.0% | 100.0% | 100.0% | 48 | 76091 |

## single_agent_rubric severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 10 | 0 | 0 | 0 |
| medium | 1 | 13 | 0 | 0 |
| high | 1 | 0 | 13 | 0 |
| unknown | 0 | 0 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
