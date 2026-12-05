# Showing the reviser its rejected draft (5 December 2026): tried and removed

A revision gets the audit's reason code and the required fix, but not the draft that was rejected. We added that draft to the revision request and reran the multi-agent system on the 11 scenarios where the model audit had rejected a draft in [route_v2](../route_v2/README.md). Same model (`openai/gpt-oss-20b` on Groq), one run each. Full results, including every draft, are in [route_eval.json](route_eval.json).

| | route_v2 (without the draft) | With the rejected draft |
|---|---|---|
| Approved and shown | 5 of 11 | 5 of 11 |
| Approved on the first draft | 0 | 5 |
| Needed a revision | 11 | 6 |
| Revisions approved | 5 of 11 | 0 of 6 |

On the six scenarios that needed a revision this time, route_v2 had approved one.

The change only affects revisions, so the five first-draft approvals are variation between single runs, not an effect of it.

## Why it was removed

The model mostly repeated the draft it was shown. Text similarity between first draft and revision on route_22, 24, 25 and 29 was 0.52 to 0.73 in route_v2 and 0.99 to 1.00 with the change; the revisions for route_24 and route_29 were identical to the rejected drafts. Unapproved drafts were still not shown: the fixed template was used.

This is one run on six revisions. The scenarios were chosen because they had been rejected before, so these figures are not comparable with the totals over all 28.
