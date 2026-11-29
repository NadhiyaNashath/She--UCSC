# Incident Analysis Eval Variants

Cases per variant: 36

| Variant | Completed | Failed | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| classifier_only | 36 | 0 | 94.4% | 86.1% | 94.4% | 4 | 80.0% | 100.0% | 36 | 25508 |
| classifier_assessor | 33 | 3 | 93.9% | 90.9% | 93.9% | 1 | 77.8% | 100.0% | 78 | 102633 |
| full_pipeline | 32 | 4 | 90.6% | 90.6% | 96.9% | 2 | 87.5% | 100.0% | 127 | 152823 |

## classifier_only severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 4 | 4 | 0 | 0 |
| high | 0 | 0 | 8 | 0 |
| unknown | 0 | 1 | 0 | 11 |

## classifier_assessor severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 0 | 4 | 1 | 1 |
| high | 0 | 0 | 7 | 0 |
| unknown | 0 | 0 | 1 | 11 |

## full_pipeline severity confusion matrix

| Expected \\ Predicted | low | medium | high | unknown |
|---|---:|---:|---:|---:|
| low | 8 | 0 | 0 | 0 |
| medium | 1 | 3 | 0 | 1 |
| high | 0 | 0 | 7 | 0 |
| unknown | 0 | 0 | 1 | 11 |

Failed case IDs and fixed reason codes are listed in each variant JSON.
