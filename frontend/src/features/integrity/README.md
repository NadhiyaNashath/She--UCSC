# Integrity status

`IntegrityStatus`, exported from `index.ts`, displays the owner-facing Integrity
notice in the expanded report-history detail. It supports **Under review**,
**Needs more information**, and **Possible duplicate**, with neutral explanations
in English, Sinhala and Tamil. Sinhala and Tamil copy needs fluent-speaker review.

The authenticated history API supplies `integrity_status`. Apply backend migration
`019_report_history_integrity_status.sql` after 018 to update its owner-scoped
query. Existing `integrity_state` remains a processing field; it is not displayed
as an accusation. Older API responses without the new field remain readable.

An explicit request or confirmed missing-information finding takes precedence
over a duplicate notice. Withdrawn, confirmed and dismissed reports hide stale
notices. Completed checks without a notice display no Integrity status.

The component takes only the neutral status enum. It never receives matching
report IDs, another reporter's text, identities, or diagnostic findings. A possible
duplicate is not a final decision about a report. The UI does not implement
moderation checks or automatically send follow-up questions.
