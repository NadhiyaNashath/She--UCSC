# Support-resource verification and ownership

**Status: no resources are seeded.** The CSV template contains only a deliberately
invalid TODO row. Do not copy it into a live database or substitute assumed numbers,
addresses, hours, languages, or organization names. The import validator rejects
TODO and incomplete rows.

## Verification checklist for each resource

Before entering a row:

- [ ] Confirm the organization's exact name and category from an authoritative
  source. Record its source URL; a URL alone is not verification.
- [ ] Call the contact number or visit the location using an independently obtained
  source. Confirm the number/address is active and reaches the named organization.
- [ ] Ask the organization to confirm its operating hours, including holidays and
  after-hours coverage. Record the exact confirmed wording and language.
- [ ] Ask which languages staff can actually support. Record only those language
  codes; do not infer language ability from a translated website.
- [ ] Confirm every district served directly with the organization. Do not infer
  district coverage from a map or from the current district-to-region config.
- [ ] Verify each localized display name with a fluent reviewer. Do not machine
  translate names, hours, addresses, or contact details.
- [ ] Record the verifier's approved role/team in `verified_by`, the date/time of
  verification in `verified_at`, and an approved future review date in
  `reverify_by`. Set `active=true` only after all checks pass.
- [ ] Record verification notes in the approved curator system, not in report data,
  model prompts, application logs, or the import CSV.

## Unreviewed prototype placeholders (2026-11-28)

The following rows in `data/support_resources.csv` and `scripts/generated_sql/03_support_resources_add.sql` contain deliberate, **unreviewed** placeholders:

- `Police Emergency Service` and `Legal Aid Commission of Sri Lanka`: `name_si` and `name_ta` are the English `name_en` copied verbatim, and `hours` is the literal text `Not listed` with `hours_language = en`. The localized names and hours have not been confirmed by the organizations or a fluent reviewer.
- `Women's Helpline 1938`: `name_si` and `name_ta` are the English `name_en` copied verbatim; the earlier Latin-script transliterations were removed. The localized names remain unreviewed.

Replace these placeholders with verified localized names and confirmed hours, and complete the checklist above, before enabling the feature in production.

## Verification cadence and owner

The proposed default cadence is **re-verify every 90 days**, pending approval by the
service owner. The database enforces each row's `reverify_by` at query time; it does
not yet enforce a centrally approved maximum interval. Never extend a date without
repeating the checks above. Deactivate a record immediately when any detail is
incorrect or cannot be reconfirmed.

**Accountable owner: unassigned.** A named SafeStep support-resource curator and
backup approver must be assigned before production records can be imported or the
feature flag enabled. The curator owns phone/visit checks, localization review,
coverage confirmation, and timely deactivation. A separate reviewer should approve
the initial record and each change to emergency-contact data.

## Import and serving controls

1. Copy the CSV template and replace every TODO with confirmed data. The resource ID
   must be a UUID; `contact_details_json`, `languages_supported_json`, and
   `districts_served_json` must be valid JSON values.
2. Run `python scripts\\import_support_resources.py path\\to\\curated.csv`. It
   rejects invalid headers, TODO/blank values, incomplete contacts, invalid
   languages/districts, duplicate IDs, malformed dates, and verification windows
   that do not end after verification. It emits SQL only after every row validates.
3. Have an authorized database operator review the output and apply it with the
   migration-owner database role. The application service role is SELECT-only.
4. The serving query requires `active`, a non-null verifier and timestamp, a
   verification time not in the future, and `reverify_by` strictly after now. Python
   repeats those checks and validates every row before returning it.
5. Until the checked-in LK district-to-region mapping is reviewed, only records
   explicitly covering all configured districts are eligible. District-specific
   records are not returned. Language ranking prefers the reporter's stored
   language and uses English only when that record also supports English.
6. Run the `/health/support-resources` health check after a data change. It reports
   readiness only; it never exposes contact details. If no verified emergency
   resource is available, the deterministic emergency path reports
   `not_configured` and emits a fixed warning event.

The lookup is read-only and carries no report-derived data. Contact cards are
materialized from verified database fields by backend code, never generated by the
model. `GET /reports/{report_id}/guidance` computes reporter-safe cards on request from persisted `referral_resource_ids`; cards themselves are not persisted per report.
reporter delivery remains a follow-up decision.
