# Routing & Analysis Output Interface

This document defines the stable interface between `IncidentAnalysisJob` (reporting analysis + tools) and downstream routing / spatial / case-management consumers.

## 1. Available Fields

### Persisted in `public.report_analyses` (Migrations `006` + `011`)
| Field | Type / Constraint | Meaning |
| --- | --- | --- |
| `report_id` | `uuid` | Opaque report identifier (scoped by `country`, `region`). |
| `country` | `text` (`^[a-z]{2}$`) | Country scope (e.g. `"lk"`). |
| `region` | `text` (1–64 chars) | Administrative reporting region. |
| `state` | `'pending' \| 'completed' \| 'failed'` | Analysis lifecycle state. |
| `incident_type` | `IncidentType` enum (11 values) | Classified incident category. |
| `severity` | `'low' \| 'medium' \| 'high' \| 'unknown'` | Monotonic post-review/escalation severity. |
| `confidence` | `numeric(3,2)` (`0.00`–`1.00`) | Analyst confidence score. |
| `red_flags` | `text[]` (7-value enum) | Safety/risk flags (`sexual_violence`, `weapon`, `injury`, `threat_to_life`, `minor_involved`, `repeated_offender`, `in_danger_now`). |
| `missing_details` | `text[]` (5-value enum) | Missing context indicators (`time`, `location`, `offender_description`, `what_happened`, `witnesses`). |
| `summary_en` | `text` (1–600 chars) | Neutral English summary of the report text only; never contains legal text or raw identifiers. |
| `needs_human_review` | `boolean` | Deterministic escalation flag from `escalation_decision`. |
| `referral_categories` | `text[]` (7-value enum) | Suggested support/authority categories (`counseling`, `legal_aid`, `shelter`, `helpline`, `police`, `women_bureau`, `medical`). |
| `referral_resource_ids` | `uuid[]` (max 60) | Verified `support_resources.resource_id` references. |
| `legal_source_ids` | `uuid[]` (max 10) | Verified `legal_sources.source_id` references. |

### Persisted in `public.report_cases` (Migrations `006` + `007`) and `public.officer_case_summaries`
| Field | Type / Constraint | Meaning |
| --- | --- | --- |
| `case_id`, `state`, `priority`, `reason` | `uuid`, enums | Escalated case metadata (`priority`: `'high' \| 'standard'`). |
| `location_kind` | `'district' \| 'coarse_point' \| null` | Spatial discriminator on `reports`. |
| `district_id` | `text \| null` | Present only when `location_kind = 'district'`. |
| `grid_id`, `centroid_latitude`, `centroid_longitude`, `resolution_m` | coarse cell fields | Present only on `reports` when `location_kind = 'coarse_point'`. |

## 2. Explicit Exclusions (Privacy & Spatial Boundaries)
- **Never exposed to routing:** `user_id`, `owner_hash`, `reporter_identities`, account name/email, NIC, raw coordinates, unredacted text, `incident_analysis_tool_audit`, or `legal_source_chunks.passage`.
- **Spatial rule:** Only `location_kind = 'coarse_point'` reports may feed hotspot clustering or route-exposure scoring. `location_kind = 'district'` reports may count only toward district-level totals and must never be expanded into administrative reference-point coordinates.

## 3. Stability Guarantees
1. **Enum stability:** Existing enum values in `IncidentType`, `Severity`, `RedFlag`, `MissingDetail`, and `ReferralCategory` will not be renamed or removed without a coordinated migration.
2. **Additive persistence:** `referral_categories`, `referral_resource_ids`, and `legal_source_ids` default to `'{}'` and are written by `save_report_analysis_references` after `complete_report_analysis`; routing consumers must tolerate empty arrays (e.g. when tools are disabled or corpus is empty).
3. **Monotonic severity:** Tool outputs can only raise `severity` or add `red_flags`; they never lower severity or clear escalation.
4. **Default-off tools:** `REPORT_ANALYSIS_TOOLS_ENABLED`, `REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`, and `REPORT_TOOL_LEGAL_INFO_ENABLED` all default to `false`.

## Garbage incident type (best-effort)

The new garbage incident type marks reports with no discernible incident content. Detection is best-effort and relies on model judgment plus a confidence threshold (>= 0.8); below that threshold the analysis is downgraded to unknown and escalates as before. Garbage analyses are saved for audit but do not create a eport_cases row unless a red flag is present. Exclusion of garbage from hotspots and officer-side views is owned by teammates and is pending.

## Deterministic lookups (application-initiated)

After the final analysis settles, `IncidentAnalysisJob` runs the enabled legal and support lookups in code instead of waiting for model tool calls:

- **Gating:** lookups run only when analysis tools are active and each tool is enabled (`supports_tool`), and only for non-`garbage` reports. A lookup is skipped when the model already called the same tool in that run.
- **Inputs:** only structured fields (`incident_type`, `red_flags`, `subject`, report language) plus the country/region context. Report text is never passed.
- **Support categories:** `counseling`, `legal_aid`, and `helpline` are queried in order.
- **Failure isolation:** each lookup has a short deadline (2 seconds) and its own try/except. A timeout or error is logged and leaves the analysis completed with whatever referrals were already found; it never fails or drops the analysis.
- **Escalation:** lookups run after `escalation_decision` and cannot change `severity`, `red_flags`, `escalate`, `priority`, or `reason`.
- **Persistence:** discovered verified resource/source IDs feed the same `save_report_analysis_references` path, so referral IDs are stored even when the model made no tool calls.
