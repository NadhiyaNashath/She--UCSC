# Reporting mobile contract mirror — implementation plan

Status: Step 4 plan only, based on the current frontend source. No screens, hooks, schemas, dependencies or API clients change in this step. The authoritative wire contract is [reporting-contract.md](../../project/docs/reporting-contract.md); backend models are in [reporting.py](../../project/app/shared/schemas/reporting.py). B's storage requirements are in [reporting-tables.md](../../project/docs/reporting-tables.md). Existing mobile reporting is not compatible with this new contract yet. This plan supersedes the reporting-specific provisional decisions in contract-decisions.md; unrelated map, journey, SOS and authentication contracts remain separate.

## 1. Frontend analysis: keep, change, remove, add

| Action | Existing behavior / planned work |
| --- | --- |
| Keep | Expo/React Navigation/Paper, shared layouts and tokens, SOS access in headers, en/si/ta i18n, screen-reader labels, optional context, transcript edit/confirm, foreground location only after a tap. Keep traveller auth, authenticatedRequest, cancellation/account-switch protections and the submit latch. UI controls do not replace backend role/ownership checks. |
| Change | Current Describe → When/where → Details → Review → Submitted becomes describe/confirm → who → when/where → consent → prepare/review → submit → confirmation, with optional details/follow-ups **after** submit. These can share screens; not every step needs a separate route. |
| Change | Replace 10–1,000 description limits with trimmed 1–2,000 Unicode code points, not JS UTF-16 units. Allow date alone, clock with configured timezone, and period plus clock. Map not_sure/unsure to the contract's unknown only where semantically equivalent; adopt the actual tap enums. |
| Change | Current in-memory account-bound draft becomes revision-aware state with optional encrypted account-bound offline text storage. Clear unredacted text on confirmed submit, logout, account switch and Start over; no audio or raw coordinates in durable storage. Plain AsyncStorage, persisted navigation/query state and backups must never contain it. |
| Change | Replace the small camelCase receipt/originalText view with the server receipt: reference, status, redacted source, English, language/provenance, consent and lifecycle actions. Translation is labelled “Machine translated”; AI estimates remain separate. |
| Remove | reportLanguageHint and language_hint from report requests; interface locale never asserts text language. Remove direct create original_text/translated_text/latitude/longitude, savedReportSchema and the old 5,000-character response assumption. |
| Remove | Hard-coded UTC+05:30 timestamp construction, date-requires-clock and clock-versus-period restrictions. Remove district-to-coordinate conversion, fixed administrative district reference points as the API source, and claims that two-decimal rounding proves the server grid rule. |
| Remove | Demo timer/sample transcript from the real voice path and successful fake report receipts from the real submission path. Synthetic contract fixtures remain test-only; do not silently fall back to mock success when the backend is unavailable. Do not remove mock map/journey services as part of reporting work. |
| Add | Stable draft/operation UUIDs, source_revision, preparation lifecycle, create/addition Idempotency-Key handling, safe errors, owner detail/status, explicit consent history actions, withdraw/delete, tap additions and at most two skippable follow-up rounds. |
| Add | Voice-language default/change control, segment review indicators, in-memory PCM capture/upload-once boundary and cleanup. Add encrypted draft-storage design and tests before claiming offline persistence. |

Current source evidence: services/contracts/incident.ts has the old form limits/time constraints and small receipt; services/api/reports.ts builds the legacy payload, derives language from i18n and uses a 90-second create timeout; reportDraft.tsx is memory-only; VoiceInputModal.tsx captures no audio; useApproximateLocation.ts rounds to two decimals; districts.ts contains fixed centres; Review shows raw draft text and Submitted shows originalText. No separate earlier analysis artifact is assumed beyond these inspected files.

## 2. Zod mirror rules

Use snake_case on the wire and explicit local view-model adapters if needed. Every object, including nested objects, is strict (reject extras, never silently strip them). No string-to-number/boolean coercion. Use actual finite numbers; boolean is never a revision/sample count. Canonical UUIDs are lowercase/hyphenated; timestamps are UTC RFC3339; dates are calendar-valid; clock is HH:mm. Optional nullable fields mirror backend omission/null rules, with text transcription_id forbidden even when null. Enumerations and cross-field rules come from reporting.py, not the legacy mobile models.

Report text uses Array.from(trimmedText).length for the 1–2,000 code-point bound, rejects blank/NUL and preserves internal spacing/scripts; JS string.length is not equivalent to Python len. Segment offsets also use code points, converting explicitly for native UTF-16 text highlighting. Zod errors may contain inputs: never log/serialize them, request data or whole failed responses. Sensitive inputs must not enter query/mutation caches, navigation params, devtools, crash breadcrumbs or analytics. Keep audio and raw coordinates out of JSON fixtures and durable draft schemas.

Planned wire schema mapping (names are proposals; each listed backend model retains its exact fields/constraints):

| Backend model/type | Planned Zod schema |
| --- | --- |
| ReportScope, ReportTime | reportScopeSchema, reportTimeSchema |
| ReportLanguage, LanguageSource, VoiceLanguage and other literals | corresponding enum schemas with exactly the backend labels |
| DistrictLocation, TransientCoordinates, CoarseLocation | districtLocationSchema, transientCoordinatesSchema, coarseLocationSchema |
| PrepareLocation, StoredLocation | prepareLocationSchema, storedLocationSchema (discriminated kind unions; transient variant never accepted in stored output) |
| TranscriptionMetadata, TranscriptionSegment, TranscriptionResponse | transcriptionMetadataSchema, transcriptionSegmentSchema, transcriptionResponseSchema |
| PrepareReportRequest, PreparedText, PreparationResponse | prepareReportRequestSchema, preparedTextSchema, preparationResponseSchema |
| CreateReportRequest, ReportReceipt | createReportRequestSchema, reportReceiptSchema |
| ConsentUpdateRequest, ConsentDecision | consentUpdateRequestSchema, consentDecisionSchema |
| TapDetailsRequest | tapDetailsRequestSchema (at least one non-null tap) |
| FollowupOption, FollowupQuestion | followupOptionSchema, followupQuestionSchema (single_choice only; unique option IDs; skippable=true; a `not_sure` option is always last) |
| FollowupSummary, FollowupState | followupSummarySchema, followupStateSchema (ready requires issued set, round=rounds_used+1, 1–3 questions) |
| FollowupAnswer, FollowupAnswerRequest | followupAnswerRequestSchema (choices only: question_id + option_id; the backend refuses text answers; skip requires empty answers) |
| StoredTextAnswer, StoredChoiceAnswer | storedTextAnswerSchema, storedChoiceAnswerSchema (no raw text field in stored answers) |
| FollowupAnswersPayload, FollowupSkippedPayload | followupAnswersPayloadSchema, followupSkippedPayloadSchema |
| AdditionBase, TapDetailsAddition, FollowupAnswersAddition, FollowupSkippedAddition, ReportAddition | additionBaseSchema and corresponding addition schemas, reportAdditionSchema discriminated by kind |
| ReportDetail, ReportReadQuery | reportDetailSchema, reportReadQuerySchema (limit 1–100/default 20, cursor ≤256, addition page ≤100) |
| IdempotencyHeaders, WithdrawalRequest, WithdrawalReceipt | idempotencyHeadersSchema, withdrawalRequestSchema (strict empty object), withdrawalReceiptSchema |
| ReportError, ReportErrorEnvelope, fixed error-code/key mapping | reportErrorSchema, reportErrorEnvelopeSchema, allowlisted local error-key map |
| LanguageClassification | Backend-internal tool output; no mobile request/client schema needed. Report language/source arrive in preparations and receipts. |

**F1 implementation checkpoint:** `src/services/contracts/reporting.ts` now implements the prepare/create/receipt, consent, tap-details, country consent-notice, and error-envelope mirrors, with contract-example tests. Live routes are `POST /reports/prepare` (200), `POST /reports` with `Idempotency-Key` (201 created, 200 replay), `GET /reports/{report_id}` (200), `POST /reports/{report_id}/withdraw` with `Idempotency-Key` (200), `DELETE /reports/{report_id}` with `Idempotency-Key` (204), `PATCH /reports/{report_id}/consent` with `Idempotency-Key` (200), and `POST /reports/{report_id}/details` with `Idempotency-Key` (200). The router returns `ReportReceipt` from GET (not the documented `ReportDetail`); consent returns `{consent_id, replayed}` (not `ConsentDecision`), withdraw returns `ReportReceipt` (not `WithdrawalReceipt`), and tap details returns `{addition_id, created, kind}` (not `ReportAddition`). Country notices are included in `GET /config/country/{code}`. These runtime shapes are mirrored without changing screens.

Transient schemas validate requests but are not persistence schemas. Private owner hashes, registry/identity/preparation-table rows, pepper and backend metadata are never mirrored in the app. No user_id or owner_hash goes on the wire; the existing expectedUserId guard is local account-race protection only. Country/district/timezone membership needs the future backend country config; syntax validation is not membership validation. Do not hard-code new production country data to fill that gap.

**Future validation schema gap:** the mandatory app-wide RequestValidationError response will have only allowlisted field names and error types as diagnostics, using detail entries with field/type (see contract implementation tasks). This needs matching backend shared models and a strict mobile validationIssueSchema/validationErrorResponseSchema during endpoint implementation; it is not present in Step 2's models. Domain errors retain ReportErrorEnvelope. Do not silently change code now or infer a new shape from arbitrary FastAPI exception bodies. Map validation errors to reporting.errors.validation locally; do not display server messages/values.

## 3. API functions, one per operation

All functions use the current traveller's access token through authenticatedRequest, relative paths with **no /api/v1 prefix**, strict response parsing and cancellation bound to the initiating account. Only resource IDs/cursors enter paths; no text, coordinates, tokens or identity in query strings. Backend ownership remains authoritative. Planned functions live behind the ReportService boundary, not screen fetch calls.

| Function | Method/path | Request → response | Success |
| --- | --- | --- | --- |
| transcribeVoice({ pcm, sampleRateHz, voiceLanguage }, context) | POST /reports/transcribe | Raw little-endian 16-bit mono PCM body (application/octet-stream), X-Sample-Rate-Hz and X-Voice-Language headers → { transcription_id, transcript, segments } | 200 |
| prepareReport(request, signal) | POST /reports/preparations | PrepareReportRequest → ready PreparationResponse | 200 |
| createReport(request, key, signal) | POST /reports | CreateReportRequest + Idempotency-Key → ReportReceipt | 201 |
| getReport(reportId, query, signal) | GET /reports/{report_id} | cursor/limit only → ReportDetail | 200 |
| addReportDetails(reportId, request, key, signal) | POST /reports/{report_id}/details | TapDetailsRequest → ReportAddition | 201 |
| getReportFollowups(reportId, signal) | GET /reports/{report_id}/followups | No body → FollowupState | 200 |
| answerReportFollowups(reportId, request, key, signal) | POST /reports/{report_id}/followups/answers | FollowupAnswerRequest → {addition_id, created, kind: followup_answers \| followup_skipped} | 201 (200 on a replay) |
| updateReportConsent(reportId, request, key, signal) | PATCH /reports/{report_id}/consent | ConsentUpdateRequest → ConsentDecision | 200 |
| withdrawReport(reportId, key, signal) | POST /reports/{report_id}/withdraw | Empty object → WithdrawalReceipt | 200 |
| deleteReport(reportId, key, signal) | DELETE /reports/{report_id} | No body → void schema | 204 |

**F2 implementation checkpoint:** `src/services/api/reporting.ts` now exports the eight requested operations. Mutations receive a caller-owned canonical UUID key; functions never generate a replacement or automatically retry, so explicit retries reuse the same action key. Prepare uses a 35-second client timeout; create uses 30 seconds and marks network/timeout/invalid-response failures uncertain. Validated backend error envelopes retain only fixed codes/keys and bounded retry metadata; local reporting error keys are present in en/si/ta. `getConsentNotice` reads the public country config route without authentication; report operations use the existing authenticated client and account-bound optional `expectedUserId`.

**F3 implementation checkpoint:** the reports service exposes these operations in API and demo modes. Demo results carry `mode: "demo"` and an explicit no-send/no-save label; API results carry `mode: "api"`. The legacy screen `submitReport` remains deprecated and has no API payload adapter; API mode rejects it until screens migrate. The old adapter is imported only by `services/api/index.ts` and its stub regression test.

Read status-specific fixed errors from contract section 12. Extend ApiError/reportErrors to preserve only validated fixed code, known message key, retryability and bounded Retry-After/field/type diagnostics. Never store raw error bodies or submitted values. Unknown codes produce a local generic key, never a raw provider/server string. PREPARE_TIMEOUT and ADDITION_PROCESSING_TIMEOUT map to “Try again”; uncertain create maps to reporting.errors.uncertain and retains its original key. 401 requests login, 403 does not offer a role bypass, 404 never distinguishes missing from not-owned, 409 is handled by its fixed code, 410 requires reprepare/new recording as appropriate, 429 observes Retry-After.

No prepare polling/background completion; allow a small client/network margin above the server's approximately 30-second prepare deadline (proposed 35 seconds, verify with deployment). Do not retain the old 90-second create timeout as a translation mechanism: translation precedes create. Set bounded operation-specific timeouts and handle uncertain writes with the same key. No login/refresh/backend logout implementation is added by reporting.

## 4. Draft, preparation and privacy lifecycle

1. Allocate an opaque draft_id and revision; each confirmed text edit increments revision and invalidates the local preparation. A location edit also invalidates it and uses a new prepare operation_id even if text revision is unchanged. Subject/time/consent changes do not require translating again. Never accept a stale/expired preparation merely because the screen still displays it.
2. Text sends no language. Voice sends si/ta/en voice_language defaulted from interface language, changeable with one tap and no blocking picker; voice_language_is_explicit distinguishes user choice from a default. Edit/confirm the transient transcript before prepare. Show segment avg_logprob/no_speech_prob-derived review flags as “Please check this part”, not calibrated confidence. “Try another language” requires a fresh recording/operation because old audio is discarded.
3. Prepare sends confirmed_text only to that operation; coordinates, if chosen, are transient prepare input only. Do not persist them even in encrypted drafts. District selection sends kind=district and configured district_id without inventing a centre. Backend coarsening is authoritative; only returned district/coarse location can enter durable prepared state. On loss of transient coordinates, ask for location again or permit skipping it.
4. Review redacted source beside English; show language uncertainty without turning unknown into English. Translation must preserve placeholders/hedges. Edit source → reprepare, never edit server English in a create payload. Get default-anonymous consent and a published en/si/ta notice version; consent sharing reveals the reporter account name/email even for someone_else, never the subject's identity.
5. Create sends preparation_id, source_revision, subject, optional time, scope and versioned consent only. A stable Idempotency-Key survives explicit retries/restarts with uncertain outcomes in encrypted account-bound operation state. Never allocate a new draft/key to work around an uncertain create. Additions/consent/lifecycle writes each have their own stable operation key; changed payload gets a new key only after the old outcome is known. Network recovery never auto-submits an offline draft.
6. Confirmed 201 immediately clears unredacted draft text, retaining only the redacted receipt and bounded safe operation metadata. Clear draft/storage keys on logout/account change/Start over, abort in-flight work and reject late completions for another account. If a write is uncertain, preserve its operation binding until explicitly resolved; warn before Start over discards that ability. No unredacted receipt.originalText surrogate survives submission.
7. Owner status/detail supports additions, at most two follow-up answer/skip rounds, consent revoke, withdraw and delete. Optional taps/questions never delay creation. Poll follow-up questions no faster than every two seconds only while relevant/foreground, stop at unavailable/complete and on logout/unmount. Withdrawal disables additions/identity re-grants; delete purges local copies and cancels work. Server delete/withdraw controls hotspot eligibility, not the mobile map cache alone.

Durable drafts may hold her own unredacted text only encrypted, tied to her account with reviewed key/backup handling, never in plaintext, audio files or telemetry. Anyone who unlocks her phone and can access her signed-in app could read the draft: encryption at rest does not solve this. Current draft storage is memory-only; offline persistence is planned, not implemented. Avoid passing unredacted payloads as TanStack mutation variables (the cache can retain them even with short gcTime); keep transient input in an owned, cleared memory controller and pass only an opaque operation handle to mutation state. No persisted query cache contains report content.

Voice release gate: prove a native path captures little-endian mono LINEAR16 PCM in memory, supports 8–48 kHz, caps 55 seconds **and** 10,000,000 bytes, and uploads once without a file URI, disk-backed blob/spool, recording cache, base64 persistence or SDK retry. The existing demo proves none of this; expo-audio's presence is not evidence of compliance. Verify Expo Go support; if the selected APIs require file recording or cannot expose memory PCM, leave real voice disabled and document the necessary native/development-build work. Do not relax the fixed no-disk rule. The backend wraps WAV in memory. Clear buffers on success/failure/cancel/background/SOS/logout. Project owner must confirm Groq organization/feature ZDR for transcription and text inference before real voice/model-bound text; until then fictional voices and redacted fictional text only. No provider key or pepper enters any EXPO_PUBLIC variable.

## 5. Files involved in later implementation

Paths below are relative to frontend/. Existing files are modified only in a future approved code step; additions are proposals using existing directories.

| Existing files | Planned change |
| --- | --- |
| src/services/contracts/incident.ts, src/services/contracts/index.ts | Replace/reporting-split provisional submission/receipt/voice service types; preserve separate AI-estimate types; export strict mirrors. |
| src/services/api/reports.ts, src/services/api/index.ts, src/services/index.ts | Implement the ten mapped operations and inject reporting service; remove old direct submission mapping and demo success fallback. |
| src/services/api/client.ts, src/services/api/ApiError.ts, src/services/auth/accessToken.ts | Reuse auth/cancellation, add safe fixed-code validation-error parsing, multipart memory transport and idempotency headers as needed; never print requests or Zod errors. Existing client supports PATCH/DELETE and void parsing; verify, do not rewrite unnecessarily. |
| src/features/reporting/reportDraft.tsx, submitReport.ts, hooks/useSubmitReport.ts | Revision/preparation/key lifecycle, account binding, safe mutation state, encrypted draft restore/clear; keep latch and no blind POST retries. |
| src/features/reporting/ReportNavigator.tsx, src/app/navigation/navigation.types.ts | Consent/who and post-submit actions; route params contain IDs only, no narratives/location/audio. |
| src/features/reporting/screens/ReportDescribeScreen.tsx, ReportWhenScreen.tsx, ReportReviewScreen.tsx | New text limits, independent time precision, who/consent, synchronous preparation and source/English comparison. |
| src/features/reporting/screens/ReportDetailsScreen.tsx, ReportSubmittedScreen.tsx, ReportScreen.tsx | Move optional taps after submit; show true receipt/reference/status and safe lifecycle actions. |
| src/features/reporting/components/VoiceInputModal.tsx, DistrictPicker.tsx, hooks/useApproximateLocation.ts, districts.ts | Replace demo voice only after capability gate; configured districts without centres; transient prepare-only coordinate boundary. |
| src/features/reporting/reportErrors.ts, src/i18n/locales/{en,si,ta}/reporting.json | Allowlisted fixed error keys, new flow/consent/translation/uncertainty/privacy labels, parity and fluency review. Notice wording/version comes from reviewed product/config, not invented client text. |
| src/features/account/authContext.tsx, src/services/queryKeys.ts, queryLifecycle.ts, queryClient.ts | Integrate encrypted draft purge, owner-bound reads and cancellation/cache cleanup only where needed; preserve existing auth/session behavior. |
| src/services/mocks/index.ts | Remove old runtime report success/demo transcription from the real reporting path; keep unrelated feature mocks and test-only fictional fixtures. |
| src/test/reportsApi.test.ts, reportSubmission.test.ts, reportServices.test.ts, reportDraft.test.tsx, reportFlow.test.tsx, serviceContracts.test.ts, apiClient.test.ts, localeParity.test.ts | Replace legacy reporting expectations and add contract/privacy, revision/retry, safe errors, consent/lifecycle and storage tests. |
| docs/contract-decisions.md, docs/architecture.md, README.md | Reconcile provisional reporting decisions and update implementation status after code lands. |

Proposed additions in existing directories: services/contracts/reporting.ts; reporting/draftStorage.ts; hooks/usePrepareReport.ts and useReportDetail.ts; screens for consent/owner detail/follow-ups only where existing screens cannot serve; focused tests under src/test/. Do not add folders or install a recorder/encryption package without the separately approved implementation plan. Keep shared AnalysisSummary available for future provenance-labelled estimates; an estimate is not a create response and its absence never blocks reporting.

## 6. Build order and acceptance gates

1. **Close backend prerequisites first:** mandatory app-wide safe RequestValidationError handler and leak tests before enabling prepare/create/additions; shared error shape; country districts/timezones; transaction/grant/RLS design; published consent notices. B's migrations and endpoint implementation are separate work, not delivered by this plan. Fix incompatible CORS methods/Idempotency-Key header support during endpoint work without changing route prefixes.
2. Implement strict Zod mirrors, explicit form adapters and the shared fictional JSON fixtures; test nested extras, user IDs, raw coordinates on create/stored outputs, language_hint, code-point limits, nullability, dates/timezones, segments and follow-up caps. Add the future safe-validation diagnostic schema alongside its backend model, not ahead of an agreed wire shape.
3. Add the ten API adapters and safe error mapping with mocked transport/status/204/cancellation tests; no fallback provider/mock receipt. Check prepare's synchronous timeout and one-upload-only audio semantics.
4. Implement revision/idempotency/account-bound memory state and encrypted offline storage; test failed/uncertain writes, owner switch, logout/Start over, stale callbacks, no sensitive query/mutation/navigation/diagnostic retention and no silent offline submission.
5. Build text-first flow: describe/who/time/location/consent → prepare → review both texts → create → reference/status. Keep SOS reachable. Test edits after prepare, expiry, double taps, server conflict and same-key reconciliation.
6. Add post-submit taps, owner detail, follow-up/skip state, consent changes, withdraw and delete. Backend owner-list GET /reports is still an **OPEN** contract; do not invent a list API or claim cross-device listing until agreed. Report-by-ID is defined.
7. Complete the voice capability/privacy spike and ZDR confirmation before wiring real recording. Verify model quality/segment metadata and cleanup using fictional voices first; typing remains available if voice is not ready. Do not ship file-based recording as an interim solution.
8. Run npm run check plus contract/privacy integration checks against the implemented backend; review en/si/ta copy, accessibility, loading/error states and native storage/recording lifecycle. Update status docs with actual evidence. No implementation, package install, native capability or live-provider verification is claimed by this document.

Stop for review before any mobile code changes.


## 7. Approved location-use clarification (documents only)

Future PreparationResponse/ReportReceipt mirrors must include server-owned location_kind=district/coarse_point, matching the location shape. Omit/null only if there is no location. Align the existing backend kind=coarse literal and schemas in a later approved code step; this plan does not claim that field is implemented now. District-only reports count solely in district-level totals, never point maps, hotspot clustering/minimum counts or route exposure. Never fill a report's coordinates from the district config, distribute it across cells or infer a point from its description. Only eligible coarse_point reports feed spatial processing. No district-only report is an incident at a reference point.

Configured centre fields/get_district_centre are legacy names for **administrative reference points**, not report/incident locations. Four decimals do not imply accuracy. Colombo's reference is well east of the city and Jaffna's may be near water; none was verified against district polygons. Someone must spot-check before the app shows any district on a map. Even after review, district reports remain non-point reports; a reviewed district label/boundary is not permission to plot their reference as an incident. No frontend code or coordinates are changed here.

Reports retain the no-query rule; the earlier cursor/limit query plan is withdrawn, and future body-based report pagination remains unresolved. C's separate authority list routes may allow only limit/cursor and require their own registered-route/dependency query-allowlist test; this is not an exception for reports. Existing authority country/region filters conflict with that future policy.

## 8. Reporter guidance screen contract (implemented)

`GET /reports/{report_id}/guidance` returns `{ status, language, resources, legal_passages, notice, localized_notice }`, where `status` is exactly `ready`, `pending`, or `unavailable`. `ReportGuidanceScreen.tsx` maps those states as follows:

| Backend status | Screen behavior |
| --- | --- |
| `pending` | Show the analysing state and re-request every 3 seconds, for at most 10 retries (about 30 seconds total), then show the retry state. |
| `ready` | Show `resources` (using `display_name`, `contact_details.phones`, `contact_details.websites`, `hours`), `legal_passages` (verbatim `passage` + `citation`, with the DEMO badge when `demo` is true), and `localized_notice`. |
| `unavailable` | Show a calm fallback using `guidance.unavailable` plus a Done action. This is not an error and is the normal result for a completed analysis with no referrals, or a failed analysis. |
| Anything else, a malformed body, or a failed request | Show the retry state with `guidance.tryAgain` and a Retry action. |

The legacy `not_ready` / `empty` statuses and the old `support_resources` / `legal_notice` fields are no longer read. `guidance.unavailable` exists in en/si/ta. The receipt's Support button navigates to this screen with only the report ID.
