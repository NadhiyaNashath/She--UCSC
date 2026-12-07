# Authority console API

Owner C. Status: implemented in `app/modules/authority`, with officer access and the action log in
[`015_authority_console.sql`](../app/db/migrations/015_authority_console.sql). **The migration is a draft for B's
review, applied to the shared Supabase project for testing.** Where it is not applied, these routes return 503. It was
first numbered 010, then 012 (only the file name changed): do not run it again on a database that already has it.

The web console that uses this API is in [`webfrontend/`](../../webfrontend/README.md) (`VITE_DATA_MODE=api`).

Migration 025 adds grouped officer review cases under `/authority/patterns`.
The [recurring incident guide](recurring-incidents.md) covers eligibility,
jurisdiction, review actions and publication of area warnings.

## Built on the reporting pipeline the mobile app uses

The console does not keep its own copy of cases or hotspots. It reads what the mobile reporting flow already
produces:

| Console | Comes from | Written by |
| --- | --- | --- |
| Case queue and case detail | `report_cases` joined with `report_analyses` and the report's metadata (migrations 006/007) | The incident-analysis worker (`app/agents/incident_analysis/job.py`) when the decision rules (`agents/orchestrator/rules.py`) escalate a report or the analysis fails |
| Officer decisions | `report_cases.state`, plus a new append-only `authority_actions` log (015) | This API |
| Hotspot areas | The hotspots module's published areas, through the shared `HotspotSource` contract (`app.state.hotspot_source`, the same source journeys uses) | The DBSCAN job (`014_hotspot_areas.sql`) or live clustering |
| District totals | District-only reports in `reports`, counted at read time | The reporting API |

So the vocabulary is the analysis worker's: the same incident types, severities, red flags and case reasons the
mobile app's reports produce. Migration 015 adds only `officer_jurisdictions`, `authority_actions` and functions;
it changes no existing table.

## Rules this API enforces

| Rule (ARCHITECTURE section 8, reporting contract) | How |
| --- | --- |
| Officers never see report text, traces, owner links or a report's own position | The SQL functions return what `officer_case_summaries` (006) exposes plus the report's date, language and coarse area: the district, or the ~1 km privacy-grid cell and its centre (ARCHITECTURE rule 8.2 lets coarse location reach authority). Every report in a cell shares that centre. Pydantic models forbid extra fields, so an unexpected column fails with 503 instead of being shown |
| Identity only under current consent | `reporter_identities` exists only while sharing is consented. Name and email are read from the Auth admin API at view time, on the case detail only, and never stored, cached, logged or returned as an ID |
| Jurisdiction from verified authorization | `officer_jurisdictions` rows (country, region) per officer. Every SQL function checks them itself; no route takes country or region. No rows: 403 |
| Own area first; the whole country read-only | The default routes show the officer's own regions. The fixed `/authority/all/...` routes show every region of the countries the officer works in, with `in_jurisdiction: false` outside their own. Decisions outside the own area are refused (403), and the reporter's identity is never returned there, even with consent. The action log stays limited to the own area |
| List routes take only `limit` and `cursor` | Enforced by `tests/test_authority_api.py::test_authority_routes_take_only_limit_and_cursor_and_opaque_ids` |
| The system recommends, the officer decides and every action is logged with who, when and why | `authority_actions` is append-only: no client access, `service_role` may only select and insert, and a trigger refuses updates and direct deletes |
| Minimum 3 reports | Hotspot areas come from the hotspots module, which never forms an area under three reports; the API also refuses (503) an area or district total under three |
| District-only reports are never mapped | They count only in district totals |
| Withdrawal and deletion remove evidence | Withdrawn reports drop out of every officer view at once. Deleting a report cascades to its `report_cases` row (006) and that case's log entries (015). Hotspot areas follow the hotspots module's withdrawal handling |

## Routes

All require an officer token. Responses carry `Cache-Control: no-store` and `"stub": false`. Errors are fixed,
content-free messages.

| Route | Returns |
| --- | --- |
| `GET /authority/cases?limit=&cursor=` | `{cases, next_cursor}`, newest escalation first. `limit` 1–100, default 50 |
| `GET /authority/all/cases?limit=&cursor=` | The whole-country, read-only view of the same list: every region of the officer's countries |
| `GET /authority/cases/{case_id}` | One case, from any region of the officer's countries, plus `identity` (`{state: "anonymous"}` or `{state: "shared", name?, email}`, own area only) and `actions`, the case's history (newest 100) |
| `POST /authority/cases/{case_id}/actions` | Body `{decision, reason}`; header `Idempotency-Key` (UUID). Own area only (otherwise 403). Returns the log entry with `case_status` and `replayed` |
| `GET /authority/actions?limit=&cursor=` | `{actions, next_cursor}`, newest first, own area only |
| `GET /authority/hotspots` | `{scope: "mine", window_days, areas, district_totals}` for the officer's own regions |
| `GET /authority/all/hotspots` | The same for every region of the officer's countries (`scope: "all"`) |

The whole-country view is two fixed routes rather than a parameter, so the list routes keep taking only `limit`
and `cursor` (reporting-contract section 21) and the caller can never name a country or region.

**Case** fields:

- `id`, `reference_code` (the code the reporter was given), `country`, `region`
- `status`: `report_cases.state`, one of `open`, `in_review`, `info_requested`, `confirmed`, `dismissed`. Nothing sets
  `in_review` yet.
- `priority` (`high`, `standard`) and `reason` (`high_severity`, `red_flag`, `low_confidence`, `unknown_severity`,
  `analysis_failed`, `reviewer_disagreement`), as the decision rules set them
- `analysis` (`completed`, `failed`, `pending`)
- `incident_type`, `severity`, `confidence` (0–1), `red_flags`, `missing_details`, `summary` (`summary_en`). These
  are null or empty when the analysis failed.
- `subject` (`me`, `someone_else`)
- `area`: `{kind: "district", district_id}` or `{kind: "coarse_point", grid_id, centre}`. `centre` is the ~1 km grid
  cell's centre, shared by every report in the cell, never the report's own position. The console pins cases there.
  District-only cases have no point and are never pinned
- `time_period`, `incident_date`, `received_at`, `language`, `escalated_at`, `updated_at`
- `in_jurisdiction`: false for a case outside the officer's own regions (whole-country view): read-only, no identity

The summary is English only: the analysis writes `summary_en`, and the console says so when the interface is in
Sinhala or Tamil.

**Action** fields: `id`, `case_id`, `reference_code`, `country`, `region`, `decision` (`confirm`, `dismiss`,
`request_info`), `reason`, `officer` (the acting officer's email at the time), `recorded_at`.

**Hotspot area**: `id` (`<region>/<area id>`), `country`, `region`, `in_jurisdiction`, `centre`, `radius_m`,
`report_count`, `intensity`, `incident_categories`, `safety_concerns`. These are the same areas, over the same 30-day
window, that travellers see on the app's Safety Map. The hotspots module is asked once per region (the officer's own,
or every region in `reporting.regions` of the country configuration for the whole-country view), all at once.
The console lists a case under an area when its grid cell centre lies within the area's radius. Categories and
concerns are empty until the hotspots job reads analysis results.

**District total**: `country`, `region`, `in_jurisdiction`, `district_id`, `report_count` (last 30 days, three or
more).

### Recording an action

- `confirm` → `confirmed`, `dismiss` → `dismissed` (both final), `request_info` → `info_requested` (can repeat).
  A decided case returns 409. The state moves in `report_cases`; the log entry is written in the same transaction.
- Phone numbers, emails and ID numbers in the reason are masked with the same redaction tool as report text
  (for example `[PHONE_1]`) before storage, and the masked reason is what is returned. Names and addresses are not
  detected, so the console asks officers not to write them.
- Same `Idempotency-Key` and same action: the stored entry is returned with `replayed: true` and nothing new is
  written. The same key with a different action returns 409. The console makes one key per reviewed action and
  reuses it if the officer presses Record again after a failure.

## Setup

1. B reviews and applies `015_authority_console.sql` after 004–007 (Supabase SQL editor).
2. Give each officer a jurisdiction, as an administrator, alongside the role and profile (see the web README):

   ```sql
   insert into public.officer_jurisdictions (officer_id, country, region)
     select id, 'lk', 'western' from auth.users where email = 'officer@example.com';
   ```

   Regions are the keys of `reporting.regions` in `app/shared/countries/lk.json`. Use fictional accounts only.

Cases appear as soon as the analysis worker escalates reports in that region. No extra step is needed.

## Verification

- `python -m pytest tests/test_authority_api.py`: routes, paging, errors, privacy, masking, the analysis vocabulary
  and hotspot areas, with mocked storage and a fake `HotspotSource`.
- `node scripts/test_authority_console.mjs`: runs 004, 005, 006, 007 and 015 in an in-memory PostgreSQL (PGlite,
  installed separately or via `PGLITE_MODULE`). It opens cases through the worker's own
  `start/complete/fail_report_analysis` functions, then checks jurisdiction, failed-analysis cases, consented
  identity, the whole-country read-only view (no identity and no decisions outside the officer's area), decisions
  moving `report_cases.state`, replay, closed cases, the append-only log, withdrawal, cascade deletion, client access
  and the three-report minimum for district totals. It never connects to Supabase.

Not verified: the migration on the real Supabase project, real officer tokens against it, and the Auth admin
lookup against real accounts.

## Open questions

| Question | Owner |
| --- | --- |
| Review 015: table names, grants, the trigger-depth rule that permits only cascaded deletes of log entries | B |
| `report_cases` has no guard of its own: the API refuses to change a decided case, but `service_role` could still update `state` directly. Add a trigger on `report_cases`? (015 deliberately leaves existing tables unchanged) | B |
| Deleting a report (or a `report_cases` row) also deletes its officer log entries (privacy over audit). Keep, or keep a content-free tombstone (who, when, decision)? | B, C, product |
| How officers get jurisdictions (agency model, admin process) | B, D |
| The whole-country read-only view changes the jurisdiction rule in ARCHITECTURE (section 8 and the scaling notes): agree it with the team and any agency policy on cross-area access | All, product |
| The whole-country map asks the hotspots module for each region separately (nine live clusterings for Sri Lanka), because `HotspotArea` carries no region. If that is slow, add `region` to the shared contract (all owners) or read stored snapshots | A, C |
| Who sets `in_review`, if anyone (for example when an officer opens a case)? | C, product |
| Sinhala and Tamil case summaries: the analysis writes English only | C (incident analysis), D |
| Hotspot categories: the hotspots job does not yet read `report_analyses`, so areas carry no incident types | A, C |
| CORS now allows the `Idempotency-Key` header (`main.py`) | D to confirm |
