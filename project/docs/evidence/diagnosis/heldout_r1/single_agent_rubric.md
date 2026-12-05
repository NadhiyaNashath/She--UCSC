# Incident Analysis Eval Variants

Cases per variant: 48

| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single_agent_rubric | 48 | 0 | 0 (0/0) | 81.2% | 100.0% | 100.0% | 0 | 100.0% | 100.0% | 100.0% | 48 | 57328 |

## single_agent_rubric severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 10 | 0 | 0 | 0 |
| medium | 0 | 14 | 0 | 0 |
| high | 0 | 0 | 14 | 0 |
| unknown | 0 | 0 | 0 | 10 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
