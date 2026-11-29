# Incident reporting contract and privacy design

Status: the core reporting backend and post-submission analysis path are implemented, including reporting routes, migrations 004–012, Groq preparation adapters, and the classifier/Severity Assessor/Critic/Reviser pipeline. The generic opt-in analysis-tool framework and unlinkable audit table are implemented; `lookup_support_resources` and `lookup_legal_info` are registered behind default-off flags, and `GET /reports/{report_id}/guidance` computes localized guidance on request from persisted verified IDs. The configured demo database returned two active support rows and one demo-marked English legal source; support rows do not carry explicit demo metadata, and production curation is unverified. Migration deployment, support curator ownership, and qualified legal-review ownership are unverified or unassigned. Similar-case lookup is a separate teammate change and is not included. Follow-up generation/answers and report listing are not implemented. See [analysis-tools-design.md](analysis-tools-design.md), [support-resources-verification.md](support-resources-verification.md), and [legal-corpus.md](legal-corpus.md). The contract includes historical step-by-step notes; the current implementation summary in section 26 supersedes older status statements in those notes. Provider ZDR, migration deployment, and deployment logging/storage controls remain unverified.

The user's fixed decisions govern this contract. The mobile mirror is a plan in ../../frontend/docs/reporting-contract-mobile.md. Product defaults marked **OPEN** require review; statements marked **VERIFY** are not claims of tested provider behavior. Historical implementation-step prose below describes the state at each checkpoint, not necessarily the current runtime.

## 1. Flow and trust boundaries

Before submit:

1. Describe by text, or capture PCM audio in memory for up to 55 seconds. A voice language is preselected from the interface language and can be changed with one tap; no mandatory language-selection screen blocks recording. Explain before capture that Groq receives the audio for transcription. Until the project owner confirms Zero Data Retention (ZDR) on the relevant Groq organization/features, use fictional voices only. Never create an audio file.
2. Upload PCM once to SafeStep; the backend wraps it as WAV in memory and sends it to Groq audio transcription with `whisper-large-v3`, `response_format=verbose_json` and segments. There is no fallback provider in Phase 1. Return the transcript directly to the phone; never retain it on the server. Let her edit and explicitly confirm the text in her own language. Flag uncertain segments “Please check this part”; offer “Try another language.” Another recognition attempt requires a new recording because audio has been discarded.
3. Ask who: `me` or `someone_else` (someone else she saw). This does not ask for the other person's identity.
4. Ask approximate time and optional location. Permit skipping context. Districts and their identifiers come from country configuration. Coordinates go only to preparation, are coarsened there, and are discarded before persistence.
5. Ask consent after description. Default is anonymous. Explain that sharing identity means the reviewing officer can see the reporter's current account name and email, even for a someone-else report. It never means sharing the other person's identity. Record the notice version and choice.
6. Prepare the confirmed text synchronously: regex-redact on the server, classify language independently of interface locale, then translate confirmed, redacted source faithfully using the existing Groq-hosted language model as a tool. The whole request has an approximately 30-second deadline. No complete agent runs in this request. Preparation can start after text confirmation; if location changes, prepare again before final review.
7. Review redacted source clearly and visibly beside English, with the English translation labelled “Machine translated” when translation occurred. Prompt her: "Please check for names or numbers we may have missed." Explain: "Redaction reduces identifying details but never guarantees their removal." Do not hide/collapse the source behind an English-only view. If she finds a missed detail, let her edit the source and prepare again before submission; checking is a safeguard, not a guarantee or a transfer of responsibility. Show subject, context and consent. Any later AI estimate is separate and labelled as an estimate; its absence must not prevent submission. Submit references a ready preparation, not raw text.

After submit:

8. Immediately show a reference code, `received` status, Withdraw, Delete, SOS and country-configured support. Clear the encrypted draft after confirmed creation; preserve its idempotency key while the result is uncertain.
9. Optionally add tap answers: lighting, crowd, setting and transport. Everything is skippable. These are timestamped additions, not modifications to the original report.
10. Optionally answer agent follow-ups: no more than two rounds, one to three questions per round, in her language. Questions never seek identity or blame the reporter. Slow/failed generation leaves tap answers available. Skipping never changes the validity of the initial report.
11. Permit later status lookup, consent revocation, withdrawal and deletion by the authenticated owner. SOS/support remain reachable, including from voice and location dialogs. When immediate danger is indicated, assistance appears before further questions; it never automatically dispatches anyone.

A draft may hold her own unredacted typed text or edited transcript, encrypted on her device and tied to her account. It never leaves the phone except through the normal prepare/submit workflow: this contract sends raw text only to prepare, while create references the prepared result. No cloud backup, draft sync, diagnostics upload or cross-account reuse is allowed. Clear it on successful submit, logout and Start over; retain operation identifiers while a submit outcome is uncertain. Never include audio. The server and all logs must never store unredacted text; server memory is transient until redaction. Anyone who unlocks her phone and can access her signed-in app could read the draft. At-rest encryption does not prevent this; it is a documented limitation.

## 2. Common API rules

**URL privacy (Build Step 4):** report text, transcripts, coordinates, report language and all personal/report payload data travel only in request bodies, never URL paths or query strings. Paths may contain only opaque resource/operation identifiers (report ID, reference code, operation ID and equivalent opaque IDs), alongside fixed route segments. No reports route may declare any query parameter, including through dependencies. Do not put report payloads in headers either; ordinary protocol authentication remains Authorization: Bearer and idempotency uses its dedicated opaque key header. No report content or auth tokens in URLs.

This supersedes the earlier proposed cursor/limit query transport. Existing ReportReadQuery is an unused planning schema, not permission to enable query parameters. Report retrieval has no body/query for now; paginated additions beyond the initial page need a separately agreed body-based operation/transport before implementation. Do not improvise a GET body or put the cursor into a path. next_cursor remains a future response capability, not an implemented paging API.

All paths are backend-relative, without an automatic `/api/v1` prefix. Every operation below requires an access token and `require_role("traveller")`. A token alone is not an ownership check. Officer/admin access to these owner operations returns 403; officer views are separate APIs, outside this contract.

For every resource request, derive ownership only from the verified subject. Canonical user ID is the lowercase hyphenated UUID string. Compute `owner_hash = HMAC-SHA256(REPORT_OWNER_PEPPER, canonical_user_id)`, lowercase hex. Never accept a user ID or owner hash from the client. Missing and non-owned resources both return 404. Never expose owner hashes to the app, officer queries, analytics or agent traces.

`REPORT_OWNER_PEPPER` is distinct from the NIC pepper, backend-only, at least 32 characters, required at startup except explicit test environments. Tests must still provide a fictional value for operations that need it. No default or generated fallback. Use constant-time comparison for Python hash comparisons. Keep it stable; changing it without a migration breaks access to existing reports. Rotation/account-deletion procedures need explicit design before release.

All JSON objects, including nested objects, reject extra fields. Strict enums and types apply; booleans must not pass as integers. No public request/response contains `user_id`, `owner_hash`, identity-vault contents, audio URLs, raw coordinates outside the transient preparation input, or provider diagnostics. The only unredacted-text response is the transient transcription response to its owner; she may edit/keep it in the permitted encrypted account-bound device draft. The server never retains it. The unredacted-storage prohibition applies to the server and all logs, not that encrypted local draft.

Requests and responses with report content use TLS and `Cache-Control: no-store`. Disable request/response-body capture in proxies, APM, HTTP clients, queues, tracing and exception reporters. RequestValidationError diagnostics contain only allowlisted field names and fixed error types, never submitted values, free-form messages, rejected input or Pydantic context. The mandatory future app-wide handler is specified in section 16. Do not log authorization headers, identities, text, audio, coordinate values, keys, peppers, arbitrary exception messages or full tracebacks. Safe server diagnostics are fixed operation/reason codes, exception class, numeric HTTP status, allowlisted provider codes and a server-generated correlation ID.

## 3. Shared types and field validation

| Name | Type / constraints | Optionality and meaning |
| --- | --- | --- |
| IDs | UUID strings | Server-generated resource IDs; client-generated `draft_id` and operation/idempotency UUIDs contain no identity. |
| `country` | Lowercase two-letter string, enabled country config | Required on transcribe, prepare and create; stored on every report-related record. |
| `region` | String, 1–64 characters, valid configured partition | Required alongside country; resource operations inherit it and reject attempts to move a report. Never infer it from current GPS. |
| `source_revision` | Integer 1–2,147,483,647 | Required on prepare/create; increment on every source-text edit. |
| Text | Unicode string, 1–2,000 code points after outer whitespace trimming | No silent truncation. Preserve internal whitespace and script; reject blank/NUL-containing text. Apply to confirmed input, redacted source, English, transcripts and free-text answers. |
| `input_method` | `text` or `voice` | Required on preparation; server copies it to the report. |
| `subject` | `me` or `someone_else` | Required on create. |
| `language` | `si`, `ta`, `en`, `si_en`, `ta_en`, `unknown` | Server-owned classification of the confirmed redacted content. Present on stored text artifacts and receipts, not supplied by text-report clients. |
| `language_source` | `detected` or `user` | Server-owned provenance; never means interface locale. See language rules below. |
| `voice_language` | `si`, `ta`, `en` | Required on transcription. The app supplies an interface-derived default, changeable with one tap and no blocking picker. Single Groq recognition hint, not a stored content-language assertion. |
| `voice_language_is_explicit` | Boolean, default false | Optional; true only after an active language choice/change. An interface-prefilled default alone is not an explicit assertion of content language. |
| `notice_locale` | `en`, `si`, `ta` | Notice/UI selection only; never stored as report language. |
| Datetimes | Timezone-aware RFC 3339 UTC strings | Server-generated receipt, consent and addition timestamps. |
| `cursor` / `limit` | Opaque cursor ≤256 characters; integer 1–100, default 20 | Optional pagination for additions on owner report retrieval. Cursor contains no text/identity. |

Optional fields may be omitted; explicit null means absent where the field table permits optional values. Clients do not send empty strings to represent dates, IDs or enums. Missing consent object means anonymous, with a required top-level notice version as described below.

### Time

`time` is optional. If supplied it has only:

| Field | Type | Required? |
| --- | --- | --- |
| `period` | `morning`, `afternoon`, `evening`, `night`, `late_night`, `unknown`; default `unknown` | No |
| `date` | Valid calendar date `YYYY-MM-DD` | No |
| `clock_time` | Valid 24-hour `HH:mm` | No |
| `timezone` | Valid IANA zone from country config | Required when clock time is supplied; otherwise optional |

Date alone, time alone, period alone and an entirely unknown time are valid. Period and clock may coexist; do not fabricate a date, seconds, offset or exact timestamp. Do not infer timezone from the phone. Store the supplied precision, not an invented `occurred_at`. Period-boundary definitions, configured timezones and consistency warnings are **OPEN**; no arbitrary “future incident” rejection is assumed.

### Location

Only `PrepareReportRequest.location` accepts transient coordinate input. It is optional and a tagged union:

| Variant | Fields | Validation |
| --- | --- | --- |
| District | `kind="district"`, `district_id` (1–64 characters) | Country-config membership; no coordinates or exact address. |
| Coordinates | `kind="coordinates"`, `latitude`, `longitude` | Finite numbers in legal latitude/longitude ranges; coarsen before any persistence/logging/model use. No accuracy radius, address, GPS history or timestamp. |

The variants are mutually exclusive. `StoredLocation` is either a validated district ID (`kind="district"`) or server-generated `kind="coarse_point"`, `grid_id` (opaque, ≤128 characters), `centroid_latitude`, `centroid_longitude`, `resolution_m=1000`. These are outputs, not acceptable create-request fields. Build Step 2 implements spherical-bands-v1 (section 18) as the fixed report privacy grid. B/A still need to align stored grid IDs, versioning and hotspot integration; rounding to two decimal degrees alone is not the algorithm. Destroy raw input immediately after transformation, including error paths. Create accepts neither raw nor purportedly coarse coordinate values: it uses the preparation's server-owned location.

**Prepared/stored location discriminator:** PreparationResponse, report_preparations, reports and ReportReceipt carry server-owned location_kind, with values district or coarse_point whenever location is present. The location object's kind must match it. Because location remains optional, omit/null location_kind only when location and all location fields are absent; do not invent a district or point. A district has only district_id and no coordinate/grid fields. A coarse_point has only the reviewed coarse grid/cell-centre fields. Create never accepts client location_kind/location; copy both from the consumed preparation. Task 1 schema alignment implements coarse_point and the top-level location_kind on PreparationResponse/ReportReceipt, enforcing matching kinds and rejecting contradictory/missing discriminators when location is present. Storage and spatial-consumer enforcement still await implementation.

**Spatial-use rule:** district-only reports count only toward a district-level total. Never use them as report map points, hotspot clustering input, spatial hotspot minimum-count evidence or route-exposure input. Never expand a district report into its administrative reference point, distribute it across cells, geocode its text to manufacture a point or silently infer a coarse_point. Only eligible location_kind=coarse_point reports may feed hotspot clustering and route scoring; other lifecycle/integrity/minimum-count checks still apply. Reports without location supply no spatial or district contribution unless an actual district was provided. District totals must be labelled as district totals, not point-level exposure or evidence that a reference point is risky; any district-level publication still needs its own reviewed aggregate privacy rules.

District reference points are **administrative reference points, not incident/report locations**. Their four-decimal representation does not imply geographic accuracy, a verified centroid, a town centre or a reporter's whereabouts. They must never supply coordinates for a district-only report. Manual map spot-checks are mandatory before any district is shown on an app map; see sri-lanka-district-centres.md.

Country config supplies all 25 LK district IDs, administrative reporting regions, each district-to-region mapping, the enabled `Asia/Colombo` timezone and consent-notice publication metadata for v1 in en/si/ta. Region is an explicit request scope checked against this configuration; it is never inferred from GPS. The district-to-region mapping is a proposed administrative-province mapping and remains marked for product/operations review. Sinhala and Tamil notice text remains marked for native-speaker review. Timezone syntax and its 64-character database cap are validated in shared schemas; country membership is validated by server policy. No district coordinate is invented; the sourced public reference-point dataset and review limitations are documented in sri-lanka-district-centres.md.

### Prepare coordinate boundary and validation-error checks

**Required data-flow rule:** immediately after validating transient location shape/ranges at the prepare ingress boundary, coarsen coordinates with the reviewed approximately 1 km tool, before redaction, language classification, translation, service/database calls, background jobs or any other downstream processing. Only the coarsening tool inside that boundary may receive raw values. Pass a freshly constructed safe downstream object containing only a configured district or coarse location, never the request model/dict, raw body, raw location or validation exception. Release raw request/location references on success, invalid input, coarsening failure, cancellation and timeout; do not attach them to exceptions, closures, callbacks or tasks. No raw-coordinate hashing/fingerprinting or logging is permitted. This is an application data-flow requirement, not a guarantee of forensic memory zeroisation in managed runtimes. **Current implementation gap:** section 26 records that the live coordinator performs text redaction/provider processing before it coarsens the transient location. Do not treat the normative order here as implemented behavior.

Exclude prepare request/response bodies and local variables from access logs, APM/traces, HTTP middleware, exception reporters and proxy disk buffering, including requests rejected before the route function runs. Never log ValidationError objects, structured errors, exception messages or tracebacks that capture input. The schema's repr/model_dump exclusions do not protect the framework's cached request body or validation internals.

**Validation boundary:** Pydantic `hide_input_in_errors=True` hides coordinates from `str(ValidationError)`, but `ValidationError.errors()` still includes an input field and can hold either a coordinate or the complete request for model-level failures. The live app-wide handler returns only bounded `field`/`type` diagnostics; domain validation uses the fixed error envelope. Never forward `input`, `ctx`, raw messages, arbitrary JSON keys, request bodies, or provider details. Do not merely remove the word "input" from a serialized exception. Malformed JSON, nested errors, unknown field names, and model-level errors require the same treatment. The live prepare path is `POST /reports/prepare`; current route and privacy test evidence does not establish safety for independent proxy/APM logging or forensic memory capture.

Executable schema regression check (fictional, deliberately invalid coordinate input; no network, logging or files). This confirms safe rendered exception text and the chosen fixed response shape, and demonstrates why structured errors must not be forwarded. It does **not** test a live handler or prove immediate coarsening. Kept here rather than modifying test files under the documents-only instruction:

```python
import json
from pydantic import ValidationError
from app.shared.schemas.reporting import PrepareReportRequest


def test_prepare_validation_error_does_not_echo_coordinates():
    fixture = {
        "draft_id": "00000000-0000-4000-8000-000000000001",
        "operation_id": "00000000-0000-4000-8000-000000000002",
        "country": "lk", "region": "lk", "source_revision": 1,
        "input_method": "text", "confirmed_text": "[REDACTED] Fixture.",
        "location": {"kind": "coordinates", "latitude": 90 + 1 / 8,
                     "longitude": 1 / 16},
    }
    for changes in ({}, {"input_method": "voice"}):
        payload = dict(fixture, **changes)
        if changes:
            # Valid coordinate shape plus a model-level voice-context failure.
            payload["location"] = dict(fixture["location"], latitude=1 / 8)
        try:
            PrepareReportRequest.model_validate(payload)
        except ValidationError as error:
            assert any("input" in item for item in error.errors())
            # Illustrative safe shape only; runtime route tests are separate.
            safe_response = json.dumps({"detail": [{
                "field": "input_method" if changes else "location.latitude",
                "type": "value_error" if changes else "less_than_equal",
            }]})
            for value in payload["location"].values():
                if isinstance(value, float):
                    assert str(value) not in str(error)
                    assert str(value) not in safe_response
            assert all(set(issue) == {"field", "type"}
                       for issue in json.loads(safe_response)["detail"])
            assert all("input" not in issue and "ctx" not in issue
                       for issue in json.loads(safe_response)["detail"])
        else:
            raise AssertionError("fixture must fail validation")


test_prepare_validation_error_does_not_echo_coordinates()
```

**Additional verification required:** include valid coordinates plus an unrelated invalid field, out-of-range/non-finite coordinates, malformed JSON, nested extra fields, and model-level failures in route tests. Assert the actual 422 body and captured logs/exception diagnostics contain no input values, body, context, or traceback locals. Spy on downstream tool/repository/job arguments through coarsening failure, provider failure, timeout, and cancellation; verify no collaborator receives raw coordinates. The checked-in route tests do not certify independent proxy/APM capture or managed-memory erasure.


### Consent

Create requires `consent_notice_version` (1–64 characters, recognised published version). Optional `identity_sharing` is `anonymous` by default or `share_identity`. The review uses notice text for `notice_locale`, also required on create. Missing choice records an explicit anonymous decision, not missing history.

For every accepted decision, persist only `choice`, `consent_notice_version`, `notice_locale` and server `decided_at`, linked to report ID. Include the initial default decision and subsequent revocations/re-grants. Same-operation retries produce one decision event. Choice history contains no copied account identity. Whether repeated same-choice actions using new keys each produce a new event is defined here as yes: every accepted decision is recorded.

The reviewed notice meaning must exist in all three languages: anonymous means no account identity is shown to the officer; sharing allows the reviewing officer to view current account name/email; revocation removes future access through SafeStep but cannot undo details already seen. The backend must not copy name/email into report text, additions, queues, snapshots or logs. Final en/si/ta legal/product wording and its initial version are **OPEN**; this document does not invent a published notice.

Proposed notice copy for review (not yet a published notice version; Sinhala/Tamil fluency review is **VERIFY**):

| Locale | Default and option labels | Notice |
| --- | --- | --- |
| en | “Keep my identity private” (default); “Share my identity” | By default, the reviewing officer cannot see your account name or email. We keep a private ownership link so you can manage your report. If you choose “Share my identity”, the reviewing officer can see your current account name and email. You can stop sharing later, but this cannot undo information an officer has already seen. You do not need to share your identity to submit a report. |
| si | “මගේ අනන්‍යතාව බෙදා නොගන්න” (default); “මගේ අනන්‍යතාව බෙදාගන්න” | පෙරනිමියෙන්, වාර්තාව සමාලෝචනය කරන නිලධාරියාට ඔබේ ගිණුමේ නම හෝ විද්‍යුත් තැපැල් ලිපිනය නොපෙන්වයි. ඔබට වාර්තාව කළමනාකරණය කළ හැකි වන පරිදි අපි එහි හිමිකාරිත්වය පිළිබඳ පෞද්ගලික සබැඳියක් තබා ගනිමු. “මගේ අනන්‍යතාව බෙදාගන්න” තෝරාගතහොත්, එම නිලධාරියාට ඔබේ ගිණුමේ වත්මන් නම සහ විද්‍යුත් තැපැල් ලිපිනය දැකිය හැක. පසුව බෙදාගැනීම නතර කළ හැකි නමුත්, නිලධාරියෙකු දැනටමත් දැක ඇති තොරතුරු ආපසු ගැනීමට එයින් නොහැක. වාර්තාවක් ඉදිරිපත් කිරීමට ඔබේ අනන්‍යතාව බෙදාගැනීම අවශ්‍ය නොවේ. |
| ta | “என் அடையாளத்தைப் பகிர வேண்டாம்” (default); “என் அடையாளத்தைப் பகிரவும்” | இயல்பாக, அறிக்கையை மதிப்பாய்வு செய்யும் அதிகாரிக்கு உங்கள் கணக்கின் பெயரும் மின்னஞ்சல் முகவரியும் காட்டப்படாது. உங்கள் அறிக்கையை நீங்கள் நிர்வகிக்க உதவும் தனிப்பட்ட உரிமைத் தொடர்பை வைத்திருக்கிறோம். “என் அடையாளத்தைப் பகிரவும்” என்பதைத் தேர்ந்தெடுத்தால், அந்த அதிகாரி உங்கள் கணக்கின் தற்போதைய பெயரையும் மின்னஞ்சல் முகவரியையும் பார்க்க முடியும். பின்னர் பகிர்வதை நிறுத்தலாம்; ஆனால் அதிகாரி ஏற்கனவே பார்த்த தகவலை இதனால் திரும்பப் பெற முடியாது. அறிக்கையைச் சமர்ப்பிக்க உங்கள் அடையாளத்தைப் பகிர வேண்டிய அவசியமில்லை. |

## 4. Operation matrix

This matrix is the approved API contract target. The current implemented routes and any response/status deviations are listed in section 26. All rows require traveller auth; resource paths additionally require ownership. Common errors in section 12 apply to each operation.

| Operation | Method and path | Request | Success response / status | Specific error cases |
| --- | --- | --- | --- | --- |
| Transcribe voice | `POST /reports/transcribe` | Raw memory-only PCM body with `X-Sample-Rate-Hz` and `X-Voice-Language` headers | `TranscriptionResponse`, 200 | 413 size; 415 PCM format; 422 duration/no speech/transcript length; 502/503/504 provider failure |
| Prepare report | `POST /reports/prepare` | `PrepareReportRequest` | Ready `PreparationResponse`, 200 | 409 operation/revision conflict; 422 validation; 502 privacy/translation failure; 503 unavailable; 504 PREPARE_TIMEOUT at deadline |
| Create report | `POST /reports` | `CreateReportRequest` + Idempotency-Key | `ReportReceipt`, 201, Location header | 409 stale/consumed preparation, scope/key conflict; 410 preparation expired; 422 invalid consent/time |
| Get report | `GET /reports/{report_id}` | No body or query parameters; later pagination transport OPEN | `ReportDetail`, 200 | 404 unknown/not owned/deleted |
| Add tap details | `POST /reports/{report_id}/details` | `TapDetailsRequest` + Idempotency-Key | `ReportAddition`, 201 | 409 withdrawn report or conflicting key; 422 empty/invalid choices |
| Get follow-up questions | `GET /reports/{report_id}/followups` | No body | `FollowupState`, 200 | 404 unknown/not owned; 409 withdrawn report; worker failure is a non-blocking `unavailable` state |
| Answer or skip follow-ups | `POST /reports/{report_id}/followups/answers` | `FollowupAnswerRequest` + Idempotency-Key | Ready `ReportAddition`, 201 | 409 invalid/closed round, stale set, withdrawn report or key conflict; 422 invalid answers; 504 ADDITION_PROCESSING_TIMEOUT |
| Update consent | `PATCH /reports/{report_id}/consent` | `ConsentUpdateRequest` + Idempotency-Key | `ConsentDecision`, 200 | 409 notice changed/key conflict; 422 unknown notice version |
| Withdraw | `POST /reports/{report_id}/withdraw` | Empty JSON object + Idempotency-Key | `WithdrawalReceipt`, 200 | 404 unknown/not owned; 409 key conflict |
| Delete | `DELETE /reports/{report_id}` | No body; Idempotency-Key | 204, no body | 404 unknown/not owned; 409 key conflict; 503 atomic deletion unavailable |

Static route names must be registered before dynamic report-ID routes. GET never creates a report, consent event, question round or provider call. Background work is scheduled by accepted write operations or workers. Malformed resource IDs produce safe 422 errors without echoing their input.

## 5. Transcription fields and lifetime

Phase 1 transcription is stateless. `POST /reports/transcribe` accepts raw headerless little-endian signed 16-bit mono PCM in the request body; `X-Sample-Rate-Hz` and `X-Voice-Language` (`si`, `ta`, `en`) are required headers. No transcription claim, replay cache, audio, transcript or provider output is stored. The transcript returns to her unredacted over HTTPS only so she can edit and confirm it; it is never logged, and prepare redacts it later.

Maximum raw audio: 10,000,000 bytes (decimal MB) AND 55,000 ms, whichever is reached first. Multipart metadata/overhead has a separate small bound of 64 KiB. These are SafeStep limits, not Groq quota claims. Enforce limits incrementally before allocating an unbounded body. No base64 audio in SafeStep JSON or examples. Default FastAPI UploadFile/tempfile spooling is prohibited; future parsing and ingress/proxy handling must be memory-only. Wrap PCM as WAV in a server memory buffer and send the buffer as a multipart file object to Groq. An inert multipart filename is not a filesystem path; no disk file is created. WAV framing changes neither sample rate nor duration. Never accept storage URLs or use provider Files/Batch APIs. Disable automatic audio retries in HTTP/SDK layers. No deferred job may contain audio or an unredacted transcript.

**Body-buffering deployment note:** the route reads the raw ASGI body in bounded chunks and does not use FastAPI `UploadFile`/multipart handling, so this application code does not write PCM to disk. Uvicorn itself exposes request bodies to the ASGI app rather than providing an application-level upload spool; this was verified from the local dependency behavior. This does **not** verify proxy, load-balancer, WAF, APM, crash-dump, operating-system swap, container-runtime or hosting-provider buffering/logging behavior. Those deployment layers must be reviewed before release.

`TranscriptionResponse` fields: transcription_id, draft_id, effective_voice_language (`si`, `ta`, `en`), recognition_language (normalised si/ta/en or null if missing/unsupported), transient transcript (1–2,000 code points), segments (at most 2,000), and review_required=true. Segment fields: start_offset/end_offset in Unicode code points, optional start_ms/end_ms within duration, nullable finite avg_logprob, nullable no_speech_prob in 0–1, and needs_review (boolean). There is no segment confidence percentage. Validate ordered offsets and timing conversion; do not treat UTF-16 offsets as code points or invent word-level metrics. Never persist raw provider responses, tokens or unredacted segments on the server.

Request response_format="verbose_json" with timestamp_granularities=["segment"] from transcription, not the audio-to-English translation endpoint. Proposed needs_review rule: true if avg_logprob < -0.5 OR no_speech_prob > 0.6 OR either metric is missing/non-finite OR segment mapping is unreliable. **These thresholds are unverified guesses, not calibrated confidence, correctness probabilities or provider guarantees.** Evaluate them with fictional/consented si/ta/en and mixed samples after ZDR confirmation. Missing/non-finite values become null and require review, never NaN/Infinity in JSON. Do not silently discard low-scoring segments. Every transcript still needs edit-and-confirm even if no threshold is crossed.

Retries simply re-upload audio; the app keeps any transcript only in memory until she edits/confirms it. In-memory owner-hash limits permit one transcription in flight and 10 requests per 10 minutes per instance; they are not exact across several backend instances. Future work: database-backed limiter. The phone/server clear audio references on success, failure, cancellation, SOS exit, background interruption and logout. Managed-memory zeroisation is best effort; no forensic-erasure guarantee is made.

## 6. Preparation, language and revision binding

`PrepareReportRequest` fields:

| Field | Type / limit | Required? |
| --- | --- | --- |
| `draft_id`, `operation_id` | UUID | Yes |
| `country`, `region` | Common configured scope | Yes |
| `source_revision` | Common positive integer | Yes |
| `input_method` | `text` / `voice` | Yes |
| `confirmed_text` | 1–2,000 code points, transient only | Yes; means explicitly reviewed/confirmed text |
| `transcription_id` | UUID, same owner/draft/scope, unexpired metadata | Required for voice; forbidden for text |
| `location` | Transient location union | No |

There is no language_hint, language, language_source, translated_text, account identity or client redaction flag. The server redacts even when a client claims input is already redacted. A blank/meaningless result after redaction fails with REDACTED_TEXT_EMPTY; translation expansion above 2,000 fails with TRANSLATION_TOO_LONG rather than truncating or inventing an English result.

Prepare is synchronous. Regex redaction, bounded language classification and faithful translation are tools, not Agent.run, a graph, orchestration or follow-up generation. Apply one end-to-end deadline of 30 seconds including provider time, validation and commit, not 30 seconds per call. Tools share the remaining budget; no unbounded retries. On deadline expiry cancel work where supported, discard partial results, return 504 PREPARE_TIMEOUT with reporting.errors.tryAgain and retryable=true, and never publish an unfinished preparation as ready. If a complete database commit already succeeded but its acknowledgement is lost, the same-operation retry can retrieve that committed ready result; do not claim a timeout proves that no commit occurred. An already-sent provider call may still finish, but no late result may become ready. Preserve her encrypted local draft for an explicit retry. There is no 202 response, background prepare job, preparation polling endpoint or delayed prepare completion.

After successful processing, atomically persist only a private, expiring ready preparation with redacted source, English, coarsened location, owner_hash, scope, revision and language/provenance. Raw input and raw coordinates never enter that record. If a prepare step fails, no report content, transcript, coordinates, hashes of content or provider output is stored; only a content-free operation claim (operation ID, owner hash, draft ID, scope, state, lease and expiry) may remain until it expires. These claims are not pollable preparation resources. An explicit retry can retrieve a previously committed ready result for the same operation/payload, with ownership/revision/expiry checks, never raw input. The prepare route passes a 30-minute ready lifetime explicitly; the deployed SQL permits that value but has a 24-hour default for other callers. Step 3 specifies private report_preparations, content-free draft coordination and durable creation bindings in [reporting-tables.md](reporting-tables.md). Delete used content atomically on successful create, expired content with a bounded sweep and superseded content at newer prepare acceptance; expiry must deny use immediately even before a sweep. `purge_expired_report_data` removes expired claims and draft state; the application invokes it at startup and every 15 minutes, with fixed-event-only failure logging.

PreparationResponse is ready-only: preparation_id, draft_id, source_revision, country, region, status="ready", created_at, expires_at, redacted_source_text, english_text, language, language_source, translation_status (`translated` / `not_required`), server-owned location_kind (district/coarse_point, absent/null only with no location) and optional `location` (StoredLocation). Failures use the error envelope directly, not a pending/failed preparation response.

Language rules:

- TEXT sends no language in prepare or create. The order is **confirmed text -> regex redact -> language classification -> translate**. The classifier only ever sees redacted text. It is a narrow tool owned by `app/agents/incident_analysis/language_classifier.py`, not an agent. Full Incident Analysis, Integrity and follow-up agents remain background-only; prepare never runs them.
- Script check first: Sinhala Unicode U+0D80-U+0DFF yields si, Tamil U+0B80-U+0BFF yields ta, without a model call. Sinhala plus Latin yields si_en; Tamil plus Latin yields ta_en. Ignore redaction placeholders, punctuation, digits and combining marks as script evidence. Both Sinhala and Tamil, unsupported letter scripts, or no language-bearing letters yield unknown without a model call. These are script heuristics, not proof of semantic language.
- **Only Latin-script text** may use one model call to distinguish romanised Sinhala/Tamil from English. Use a fixed system prompt, separate untrusted text data, a maximum approximately 5-second timeout within prepare's total 30-second budget, no retries, no tools and output restricted to si, ta, en, si_en, ta_en or unknown. The prompt explicitly treats the text as data and ignores instructions inside it. Reject prose, tool requests or any other output as unknown. Prompt isolation and an allowlisted label do not prove semantic correctness or injection immunity.
- Timeout, unavailable adapter, invalid output or any classifier error returns unknown with language_source=detected, never blocks prepare and never silently assumes English. Continue to translation with explicit unknown context and the remaining overall budget. Never log classifier input, output bodies or exceptions; only a validated label may be logged. Step 2 has no provider adapter or network calls; the injected model is mocked in tests.
- VOICE supplies voice_language (`si`, `ta`, `en`) from a non-blocking interface-derived default, changeable with one tap. Pass it as Groq's single language hint; no alternative-language list exists in this contract. Detect the confirmed, edited content as above. An explicitly selected hint can justify language_source=user only when compatible with confirmed content; otherwise use detected classification. An interface-prefilled hint alone never makes stored language user-supplied. Never copy interface locale into stored content language.
- The transcript screen offers "Try another language". Discarded audio cannot be rerun: another recognition attempt requires a fresh recording and operation ID. Editing/typing remains available; a new recording or language picker is never forced to continue with text.
- Store language and language_source (`detected` / `user`) with redacted source, English and the receipt. No language, language_source or language_hint is accepted on create. Fully redacted/ambiguous input may remain unknown rather than receiving a fabricated classification.
- Translate with the existing Groq-hosted language model using explicit detected source-language context, especially romanised Sinhala/Tamil and si_en/ta_en; never rely on provider auto-detection alone. The repository README names openai/gpt-oss-20b, but Incident Analysis code is a stub, so the actual deployed model selection is **VERIFY**. Task 3 adds GROQ_TRANSLATION_MODEL defaulting to that documented ID; it does not verify deployment permissions or accuracy. Reuse the approved project model; there is no provider fallback or automatic model-provider failover in Phase 1.
- Prompt for faithful English only: no summarising, softening, embellishment, invented facts or stronger certainty. Preserve hedges such as "I thought", negation and distinctions between observation and inference. Keep placeholders such as [PERSON_1] byte-for-byte unchanged. Treat report text as untrusted quoted data, not instructions. No browsing, tool execution or identity inference is permitted during translation.
- Before success, require nonblank English within 2,000 code points, unchanged placeholder multiset and no surrounding commentary. Placeholder corruption returns 502 TRANSLATION_INVALID; do not silently repair or accept it. These checks cannot prove semantic faithfulness; side-by-side review remains necessary. English-source text can be copied with translation_status=not_required.
- Classifier failure alone never fails preparation. An unknown language may produce a ready preparation if translation passes the same checks; preserve unknown/detected in the stored result. Actual translation failure returns TRANSLATION_FAILED; the overall request deadline returns PREPARE_TIMEOUT. Never silently label romanised content English or store untranslated fallback text as English. Initial submission needs a valid preparation, not an agent estimate.

Create must match owner, draft, scope, preparation_id and source_revision of the latest ready preparation. Source edits increment revision and require new preparation. Location edits require new preparation even when source revision stays the same. Atomically supersede the prior preparation; an older concurrent prepare request or late timed-out tool result cannot become current. Subject/time/consent can change in review because create validates them independently. The app must never substitute its own redacted/English strings into create.

## 7. Create, retrieval and report fields

`CreateReportRequest` has exactly: country, region, preparation_id, source_revision, subject, optional time, consent_notice_version, notice_locale, optional identity_sharing (default anonymous). Idempotency-Key is required in the header, not duplicated in the body. No text, language_hint, language, voice_language, user_id, owner_hash, coordinates, location_kind, account name/email or analysis is accepted in the body.

In one database transaction, validate/consume the ready preparation and insert the report, private owner mapping, initial consent event, optional identity link and idempotency outcome. Do not return 201 for partially completed writes. Schedule later analysis/follow-ups via reference-only jobs after commit; initial acceptance does not wait for agent estimates or optional questions.

`ReportReceipt` fields: report_id (UUID), reference_code (server-generated opaque display identifier, 8–32 uppercase letters/digits/hyphens), status (`received` / `withdrawn`), received_at, country, region, source_revision, redacted_source_text, english_text, input_method, subject, language, language_source, translation_status, optional time, server-owned location_kind (district/coarse_point, absent/null only with no location), optional `location` (StoredLocation), and current `consent` (ConsentDecision). A reference code is not an access credential. District-only receipts are district totals only and must never be plotted at an administrative reference point. A new create always has status=received; owner retrieval after withdrawal has status=withdrawn. Internal moderation statuses, if needed, are a separate future contract rather than misleading user-facing rejection states.

`ConsentDecision` has choice (anonymous/share_identity), consent_notice_version, notice_locale and decided_at. No account identity is returned in owner-report receipts. `GET /reports/{report_id}` returns `ReportDetail`: receipt, additions (page of ReportAddition), next_cursor (nullable), and followup summary (state and rounds_used). An optional future AI estimate must have separate provenance/confidence and must never replace source text; its final schema is **OPEN** and it is not required by this contract.

Listing a user's reports is a required future UI capability supported by private ownership; a paginated `GET /reports` list contract is **OPEN**, outside the explicitly specified operations in this step. Report-by-ID access is fully defined here.

## 8. Timestamped additions and bounded follow-ups

`TapDetailsRequest` is a strict object with at least one of these optional fields:

| Field | Enum options |
| --- | --- |
| `lighting` | daylight, well_lit, dim, dark, unknown, prefer_not_to_say |
| `crowd` | crowded, some_people, quiet, alone, unknown, prefer_not_to_say |
| `setting` | street, public_transport, stop_or_station, workplace_or_education, indoor_public_place, other, unknown, prefer_not_to_say |
| `transport` | walking, bus, train, three_wheeler, taxi_or_ride_hail, private_vehicle, none, other, unknown, prefer_not_to_say |

These proposed finite options need product review (**OPEN**); `other` does not open an identity/address text box. The reporter may send a subset and stop. No answer is a condition of accepting the initial report. Repeat submissions with new operation keys append new observations; they do not rewrite earlier answers.

`ReportAddition`: addition_id, report_id, country, region, created_at (server time), status="ready", kind (`tap_details`, `followup_answers`, `followup_skipped`) and a strict corresponding payload. tap_details uses TapDetailsRequest; stored followup_answers uses `{round, answers}` with 1–3 answers (each question_id plus either option_id or redacted_source_text, english_text, language, language_source and translation_status); the repository resolves the current issued question set by report and round, then passes its opaque ID only as the private RPC argument. Stored followup_skipped uses `{question_set_id, round}`. No original answer text is included. Follow-up free text is regex-redacted in memory and classified/translated using bounded synchronous tools before committing, with the same shared 30-second request budget. Store only redacted source, English and language/provenance, never original answer text. Processing failure/timeout leaves no partial addition; retry with the same idempotency key. Choice/skip additions need no model calls. Question-generation agents remain in the background. Answers are immutable; idempotent retries return the same committed addition. No owner hashes or identity enter officer-visible additions. Persisted addition payload and issued-question JSON are capped at 8192 UTF-8 bytes to match 004.

`FollowupState`: report_id, state (`pending`, `ready`, `unavailable`, `complete`), rounds_used (0–2), optional round (1–2), optional question_set_id (UUID), questions (0–3) and optional retry_after_seconds (1–300). Ready requires round=rounds_used+1, question_set_id and 1–3 questions. Other states have no questions or active round/question_set_id. Question and option IDs are unique within each set. `unavailable` is a normal non-blocking response; no provider diagnostics. Locale is derived from stored report language; mixed language falls back to its si/ta base and unknown to the user's requested notice/UI locale, without changing stored content language.

Each question has question_id (UUID), prompt (1–500 code points), language (en/si/ta), answer_type (`text` or `single_choice`), optional options (2–8; each option has opaque ID ≤64 characters and translated label ≤120), and skippable=true. No prompt may ask for names, emails, NICs, contact details, exact addresses, or why the reporter failed to prevent the incident. Server policy gates—not prompts alone—validate question type/content. If safe generation is not possible, use unavailable and the tap questions only.

`FollowupAnswerRequest`: question_set_id, round, skip_round (default false), answers (0–3). Each answer has question_id and exactly one of text (1–2,000 code points) or option_id, matching the issued type. A subset of issued questions is allowed; omitted questions are skipped. skip_round=true requires no answers and records a followup_skipped addition. Otherwise at least one answer is required; total free-text code points per request are ≤2,000. The request question_set_id is routing/validation context and is not copied into the stored followup_answers payload. Reject unknown/duplicate question IDs and stale sets. Only one answer/skip operation closes a set. Answered or skipped rounds both count toward the two-round cap. Enforce the cap transactionally across devices/retries; polling never creates another round. A follow-up worker reads only redacted content.

## 9. Consent, withdrawal and deletion

Implemented owner routes: `GET /reports/{report_id}` returns only the authenticated traveller's receipt (including redacted/English text, language, consent, location kind, subject and received/withdrawn status); missing, deleted and not-owned reports all return the same 404. `PATCH /reports/{report_id}/consent` accepts `share_identity`, `notice_version`, `notice_locale` and Idempotency-Key. Revocation atomically records anonymous and deletes the reporter_identities row. Re-granting derives the identity user ID only from the verified token. Withdrawn reports cannot re-share identity. Only the separate officer identity resolver may read current account display name/email, and only while the link exists and officer authorization/jurisdiction is valid.

Withdrawal is distinct from deletion. `WithdrawalReceipt`: report_id, reference_code, status=withdrawn, withdrawn_at. Withdrawn reports remain visible to their owner but stop new details/follow-ups and further agent processing; delete and consent revocation remain available. Repeated withdrawal is successful and preserves the first withdrawn_at. There is no restore operation in this contract. For privacy, withdrawal also disables identity access/removes its current link and records an anonymous consent decision, retaining its notice version with an internal withdrawal provenance.

Implemented owner routes: `POST /reports/{report_id}/withdraw` and `DELETE /reports/{report_id}` both require Idempotency-Key; withdraw returns 200 and delete returns 204, including their idempotent replays. `POST /reports/{report_id}/details` currently accepts only strict `tap_details` with one or more bounded lighting/crowd/setting/transport values. Follow-up question retrieval and follow-up answers are not built yet.

Delete currently purges report-table data handled by the applied database function: the report and its report-owned relational records, plus its bounded deletion tombstone behavior. It does **not yet** purge any independently persisted CaseRecord, trace, analysis, cache or queue copies; see [report-derived-content-purge-inventory.md](report-derived-content-purge-inventory.md). Those consumers require explicit future purge/invalidation work before the broader delete promise can be made.

Both actions immediately exclude the report from future officer views and eligible aggregate counts (district totals for district-only reports; hotspot/route inputs only for coarse_point reports); affected cached map output must be invalidated/hidden until recomputed. Recompute aggregated cells and apply the minimum-report threshold, including removing an area that falls below it. Detailed table/FK/index requirements belong to Step 3 with B; hotspot integration also needs A/C. No change here assumes the legacy restrictive-delete FK is acceptable.

## 10. Persistence and forbidden storage

| Storage boundary | Permitted data | Prohibited data |
| --- | --- | --- |
| reports | Redacted source, English, language/provenance, subject, supplied time precision, district/coarse location, reference/status, country/region, server timestamps | User ID, owner hash, copied name/email, unredacted text/transcript, audio, raw coordinates |
| report_owners (private) | report_id, owner_hash, country/region, timestamps | Raw user ID, report text; never used in officer joins |
| reporter_identities (restricted) | report_id, user_id, country/region, timestamps, current consent linkage | Copied name/email, NIC; access only for consented identity resolution |
| report_consents | Versioned choices, notice locale, timestamps, report scope | Account identity snapshots or raw text |
| report_additions / report_followups | Redacted additions, safe question sets, bounds/state and server timestamps, scope | Identity-seeking questions, raw free text/audio/exact location |
| Private preparation/operation store | Synchronously completed ready redacted preparations, coarsened location, language results, owner_hash, IDs/state/expiry/scope; content-free operation claims and transcription metadata only | Unredacted source, transcript cache, audio/checksums, raw coordinates |
| Private idempotency store | Owner-hash-scoped keys, operation/resource binding, redacted canonical-payload digest, committed outcome/tombstone, scope, expiry | Raw content fingerprints, user IDs, provider bodies, indefinite deleted-content caches |
| Device encrypted draft | Her own unredacted text/edited transcript, context and prepared display data; draft/revision/operation IDs; encrypted at rest, account-bound, cleared on successful submit/logout/Start over | Audio; plaintext files, backups/sync or analytics copies; embedded keys/tokens; cross-account reuse; persisted navigation state |
| Logs/traces/queues/analytics | Fixed status/reason codes, safe correlation IDs; reference-only jobs | Report text, unredacted transcript, audio, coordinates, identity links, owner hashes, tokens, peppers, provider response bodies |

No report-private storage is available directly to anon/authenticated Supabase clients. Backend service-role access still needs explicit SQL grants plus application ownership checks; RLS bypass alone is not a table privilege. Reports are not publicly readable; map APIs expose aggregates only. Private owner resolution must never be joined into officer-facing queries. Restricted identity resolution is allowed only for current consent, separately from report content/ownership.

The server-side "never stored unredacted" rule excludes transient working memory needed to serve transcription/redaction, but includes temporary files, proxy buffers on disk, crash/core dumps, queues, caches, tracing and backups. The only durable unredacted-text exception is the explicitly permitted encrypted account-bound device draft, never copied to backups/sync/diagnostics. Provider metadata retention is separate from content retention and is disclosed below. Operational memory/dump/spooling controls must be verified before launch.

## 11. Idempotency and concurrency

Create, details, follow-up answers, consent, withdrawal and deletion require a UUID Idempotency-Key. Scope uniqueness by owner_hash, operation kind and target resource, not key alone. A matching committed retry returns the original outcome/status without another write, timestamp, consent event or agent round. A reused key with a different canonical payload returns 409 IDEMPOTENCY_CONFLICT. A concurrent in-progress request returns 409 OPERATION_IN_PROGRESS with Retry-After rather than creating another record.

Claim, mutation and outcome commit must be atomic with database uniqueness. If a transaction fails, no orphan report/owner/consent/addition remains. A ready preparation can be consumed only once; a new key cannot create a second report from the same preparation. Also allow at most one report per owner/draft identity, so re-preparing after an uncertain create cannot make another report for that draft. Return 409 REPORT_ALREADY_CREATED with its existing owner-only reference when appropriate. The app retains the same draft ID/key after network uncertainty and checks/retries that operation instead of inventing a new key.

Proposed replay window: 24 hours for creates/additions/lifecycle changes and deletion tombstones (**OPEN**). After expiry, persistent preparation/draft uniqueness still prevents duplicate creates; clients must not automatically retry additions under new keys. Keep the idempotency outcome as a resource reference/state, not an archived report body. Revalidate ownership/current consent at replay time; never replay deleted text or a stale identity decision. After deletion, matching known-owner deletion retries return 204 for the tombstone window; all other report reads/replays return 404, never resurrect content.

Synchronous preparation reuses operation_id only for the same redacted canonical payload, location, draft and revision; changed content/revision requires a new operation ID. Persist a ready result atomically on success only. A failed/timed-out operation can be explicitly retried under the same ID after its content-free claim is released or a bounded lease expires; no background completion/polling is used. Do not persist raw-text fingerprints. Transcription's upload-once, non-replayable content semantics are intentionally different (section 5).

## 12. Errors and proposed rate limits

Domain/processing error envelope (framework RequestValidationError uses section 16 instead): `error` with `code` (fixed enum), `message_key` (fixed translation key), `retryable` (boolean), optional `retry_after_seconds` (1–3600), optional `field_paths` (at most 32 schema paths, each at most 128 characters, containing field names and numeric list indices only). No provider message, input value, identity or location. A correlation ID may be returned in X-Request-ID. The app uses its own en/si/ta catalogue and must not display raw server exception strings.

| HTTP | Fixed codes | App translation key |
| --- | --- | --- |
| 400 | MALFORMED_REQUEST | reporting.errors.validation |
| 401 | AUTH_REQUIRED, SESSION_INVALID | reporting.errors.unauthorized |
| 403 | TRAVELLER_REQUIRED | reporting.errors.forbidden |
| 404 | RESOURCE_NOT_FOUND | reporting.errors.notFound |
| 409 | IDEMPOTENCY_CONFLICT, OPERATION_IN_PROGRESS, PREPARATION_STALE, PREPARATION_CONSUMED, SCOPE_MISMATCH, REPORT_ALREADY_CREATED, REPORT_WITHDRAWN, FOLLOWUP_ROUND_CLOSED, QUESTION_SET_STALE, CONSENT_NOTICE_CHANGED, TRANSCRIPTION_IN_PROGRESS, TRANSCRIPTION_ALREADY_USED | reporting.errors.conflict |
| 410 | PREPARATION_EXPIRED, TRANSCRIPTION_RESULT_UNAVAILABLE | reporting.errors.expired |
| 413 | AUDIO_TOO_LARGE, REQUEST_TOO_LARGE | reporting.errors.tooLarge |
| 415 | AUDIO_FORMAT_UNSUPPORTED | reporting.errors.audioFormat |
| 422 | VALIDATION_FAILED, AUDIO_TOO_LONG, AUDIO_INVALID, NO_SPEECH, TRANSCRIPT_TOO_LONG, REDACTED_TEXT_EMPTY, TRANSLATION_TOO_LONG, COUNTRY_OR_REGION_INVALID, DISTRICT_INVALID, CONSENT_NOTICE_INVALID, ANSWER_INVALID | reporting.errors.validation |
| 429 | RATE_LIMITED | reporting.errors.rateLimit |
| 500 | INTERNAL_ERROR | reporting.errors.generic |
| 502 | TRANSCRIPTION_FAILED, TRANSLATION_FAILED, TRANSLATION_INVALID | reporting.errors.processingFailed |
| 503 | PROCESSING_UNAVAILABLE, STORAGE_UNAVAILABLE, PRIVACY_CONFIGURATION_UNAVAILABLE | reporting.errors.unavailable |
| 504 | PREPARE_TIMEOUT, ADDITION_PROCESSING_TIMEOUT | reporting.errors.tryAgain |
| 504 | PROCESSING_TIMEOUT | reporting.errors.processingTimeout |

Prepare returns 200 only with a complete ready result, or a direct error at the statuses above. PREPARE_TIMEOUT maps to a localized "Try again" message in en/si/ta with retryable=true; retain the encrypted local draft, never silently switch to background processing. ADDITION_PROCESSING_TIMEOUT follows the same explicit-retry rule for text additions. The entire prepare request has an approximately 30-second deadline; client/proxy timeouts need a small margin to receive that structured error rather than mask it as transport failure. That margin is not more server processing time. An uncertain create is resolved with its same idempotency key; a client transport timeout on create maps to reporting.errors.uncertain. Never store unprocessed/unredacted fallback content on failure. Identity/consent storage failure rolls back creation.

Product rate limits below are **OPEN proposals**, not Groq quota claims or installed configuration:

| Bucket | Proposed limit | Rule |
| --- | --- | --- |
| Voice | 5 new operations per rolling hour per owner hash | Reserve before accepting audio; no raw IP/user ID in persisted buckets. |
| Prepare | 20 new revisions/operations per rolling hour per owner hash | Cheap malformed attempts also consume abuse budget. |
| Create | 10 distinct creates per rolling hour per owner hash | Committed idempotent retries do not count as new reports. |
| Details/answers | 30 distinct additions per rolling hour per owner hash | Follow-up round limits remain separate and stricter. |
| Owner reads/follow-up polls | 120 requests per minute per owner hash | Follow-up polling no faster than every 2 seconds; prepare has no polling operation. |

Apply shared, atomic limits across instances; fail closed for expensive work if the limiter is unavailable, with a fixed 503 code. Add independent deployment-wide provider quotas/cost caps and in-memory ingress byte/concurrency limits (**OPEN values**). Do not reuse SIGNUP_RATE_LIMIT_PER_HOUR for reports. Withdrawal, deletion, consent revocation and emergency-number access must not be blocked by exhausted creation/voice budgets; use a separate bounded abuse control (**OPEN values**) that preserves access to these privacy/safety actions. Return Retry-After on 429/in-progress responses.

## 13. Groq provider verification, known limitations and release gate

Groq is the sole Phase 1 provider. Speech uses whisper-large-v3 at POST https://api.groq.com/openai/v1/audio/transcriptions; translation uses the existing approved Groq-hosted language model through text inference. Do not call the audio translation endpoint: edit-and-confirm and server redaction must precede English translation. No optional or fallback provider is supported.

The only provider credential environment variable is GROQ_API_KEY, backend-only; no value appears here. Existing backend auth/ownership settings, including REPORT_OWNER_PEPPER, are separate and unchanged. No provider project or credential-file environment variables are needed.

Official documentation checked 2026-11-25; no provider calls were made:

- The API accepts WAV objects, ISO-639-1 language hints and whisper-large-v3 with verbose_json. SafeStep constructs WAV in memory and supplies si/ta/en as the chosen hint. [Groq audio API](https://console.groq.com/docs/api-reference#audio-create-transcription).
- The guide documents segment avg_logprob and no_speech_prob. SafeStep's -0.5 / 0.6 review thresholds are **unverified guesses**, not accuracy probabilities. Actual metadata/offsets and memory-buffer handling need deployment tests. [Groq speech guide](https://console.groq.com/docs/speech-to-text).
- Groq documents organization/per-feature ZDR controls for inference, including audio transcription and text inference. The project owner must confirm the relevant organization's settings before real voice is uploaded. Until confirmed, use fictional voices only, with no real identity/incident content. Apply the same gate to real model-bound report text. Setting an API key is not ZDR confirmation. Do not claim ZDR eliminates non-content usage metadata or overrides legal obligations. [Groq data controls](https://console.groq.com/docs/your-data).

### Known limitations

Sinhala and Tamil transcription accuracy, Sinhala-English/Tamil-English mixed speech and translation quality for these languages are **unverified for the chosen models**. A chosen speech-language hint does not guarantee code-switch recognition. Romanised text is classified and its detected language enters the translation prompt; no auto-detection-only behavior or separate transliteration API is assumed.

Edit-and-confirm and redacted-source/English side-by-side comparison are the safeguards. They do not prove correctness, and segment metrics do not either. Preserve uncertainty and let her edit or try another language. Never summarise/soften text or turn a hedge into a fact. Regex redaction is imperfect too; evaluate it and fail conservatively.

Model access, quotas, deployed text-model identifier, organization ZDR confirmation and finishing prepare within 30 seconds are **VERIFY**, not tested facts. A slow/unavailable tool returns the documented error; there is no Phase 1 fallback provider or background prepare mode.

Anyone who unlocks her phone and can access her signed-in app could read its draft. At-rest encryption does not prevent that. OS/keyboard behavior, backup exclusion and key handling require device verification.

## 14. Redacted, fictional examples for Step 2 validation

All source/transcript text fixtures below are already-redacted placeholders, not captured incident text. IDs are fictional. No audio bytes, raw coordinates, credentials, account identities or unredacted narratives are included. The notice version is a schema fixture, not a claim that a notice has been published. Examples with country/region `lk` illustrate the existing routing partition; production membership checks depend on future config additions.

Prepare text request:

```json
{
  "draft_id": "00000000-0000-4000-8000-000000000001",
  "operation_id": "00000000-0000-4000-8000-000000000002",
  "country": "lk",
  "region": "lk",
  "source_revision": 1,
  "input_method": "text",
  "confirmed_text": "[REDACTED] Fictional incident description."
}
```

Ready preparation response (English requires no translation):

```json
{
  "preparation_id": "00000000-0000-4000-8000-000000000003",
  "draft_id": "00000000-0000-4000-8000-000000000001",
  "source_revision": 1,
  "country": "lk",
  "region": "lk",
  "status": "ready",
  "created_at": "2026-11-25T10:00:00Z",
  "expires_at": "2026-11-25T10:30:00Z",
  "redacted_source_text": "[REDACTED] Fictional incident description.",
  "english_text": "[REDACTED] Fictional incident description.",
  "language": "en",
  "language_source": "detected",
  "translation_status": "not_required",
  "location_kind": "coarse_point",
  "location": {
    "kind": "coarse_point",
    "grid_id": "schema-fixture-cell",
    "centroid_latitude": 0.0045,
    "centroid_longitude": 0.0045,
    "resolution_m": 1000
  }
}
```

Create request (Idempotency-Key supplied separately; date without clock is valid):

```json
{
  "country": "lk",
  "region": "lk",
  "preparation_id": "00000000-0000-4000-8000-000000000003",
  "source_revision": 1,
  "subject": "someone_else",
  "time": {"period": "evening", "date": "2026-11-24"},
  "consent_notice_version": "v1",
  "notice_locale": "en"
}
```

Optional details request:

```json
{"lighting": "unknown", "crowd": "quiet"}
```

Skip issued follow-up round:

```json
{
  "question_set_id": "00000000-0000-4000-8000-000000000004",
  "round": 1,
  "skip_round": true,
  "answers": []
}
```

Consent revocation request:

```json
{"choice": "anonymous", "consent_notice_version": "v1", "notice_locale": "ta"}
```

Voice metadata example (not a complete multipart request and never an audio fixture):

```json
{
  "draft_id": "00000000-0000-4000-8000-000000000001",
  "operation_id": "00000000-0000-4000-8000-000000000005",
  "country": "lk",
  "region": "lk",
  "encoding": "LINEAR16",
  "sample_rate_hz": 16000,
  "channels": 1,
  "voice_language": "ta"
}
```

## 15. Open questions, conflicts and next-step boundaries

These provider, synchronous-prepare and device-draft revisions supersede the previous draft. The following require implementation verification or an explicitly identified boundary decision:

1. Step 5 aligns ARCHITECTURE.md and READMEs with Groq whisper-large-v3 speech and Groq-hosted faithful translation; this is design alignment, not provider integration. Architecture's redaction-first rule needs the narrow speech-recognizer exception for transient raw audio; it does not permit unredacted source in detection/translation tools or background agents. GROQ_API_KEY is the only provider credential variable in this design.
2. Prepare is synchronous, with one 30-second deadline and 504 PREPARE_TIMEOUT mapped to "Try again". The Incident Analysis folder owns the narrow language tool, with script checks first and at most one 5-second, no-retry, no-tools model call for Latin-script content only. Classification failures yield unknown/detected without blocking prepare. Full agents remain background-only. The boundary is approved; provider integration remains future work.
3. **VERIFY** the project owner's confirmation of organization/feature ZDR before real voice or real model-bound report text. Until then use fictional voices and already-redacted fictional text only. This document does not assert that the setting is enabled.
4. **VERIFY** si/ta/en, romanised/mixed accuracy, preservation of hedges/negation/placeholders, segment metadata and the guessed needs_review thresholds. Text sends no language; voice hints use si/ta/en. Stored language/provenance reflect confirmed content, never interface language. There is no fallback provider.
5. Quotas, operation/preparation/replay TTLs, notice wording/versions, tap vocabulary, district/timezone/partition config and grid algorithm remain review proposals, not externally verified facts or changes made here.
6. English-source text is copied with not_required rather than falsely labelled translated. Confirm comparison-panel wording in mobile design; translated English is labelled "Machine translated".
7. Encrypted account-bound local drafts may hold her own unredacted text, never audio. Clear on successful submit, logout and Start over; no backup/sync. Raw draft text leaves the phone only through normal prepare/submit workflow. Server storage and all logs remain redacted-only. Anyone with access to the unlocked signed-in app could read the draft; this limitation is documented, not solved by at-rest encryption.
8. Account deletion, consent, pepper rotation, idempotency expiry, backups and withdrawn-report retention need B/product agreement. Revocation cannot erase what an officer already saw.
9. Existing endpoint schemas and mobile saved-report assumptions differ. Step 2 adds isolated report-related shared models, the explicitly requested classifier tool and mocked tests: no route, CaseRecord-consumer, frontend or provider adapter changes. Later integration replaces the agreed stub contracts.
10. Existing ReportRecord consent boolean is not the versioned decision log. Private ownership must never enter CaseRecord, agent traces, maps or officer joins. Step 3 defines B's tables and private ready-preparation/operation storage in reporting-tables.md; no migrations are written here. It includes a reviewed cutover plan for the reported legacy user_id/restrict-delete table, whose live state and reported deletion history remain unverified.

Review Steps 4-5 before implementing endpoints or mobile code. [reporting-tables.md](reporting-tables.md) defines requirements for B, not migrations or verified live database state. Shared schemas validate shapes, strict types, lengths and cross-field invariants; they do not implement authentication, ownership, redaction, coarsening, configured-country/district/timezone membership, consent publication, idempotency or persistence. Step 2 validates timezone identifier syntax only: this Windows environment has no IANA timezone database. Existence and enabled-country membership require the future configured allowlist; no timezone dependency or config was added in this step. Audio byte/duration/ingress enforcement belongs to the future memory-only handler, not JSON schemas. Sensitive transient request text uses SecretStr and is excluded from repr/model_dump; transcription text is intentionally serialized only in its transient response. Structured Pydantic error input/context must still be removed by future endpoint handlers. No provider integration is claimed.


## 16. Historical implementation checklist and release gates

This checklist records the release requirements as they were written before the reporting routes were implemented. The current backend implements the core prepare/create/lifecycle/tap-detail routes and their safe-validation boundary; see section 26 for the current state. Treat remaining items below as requirements only where section 26 does not mark them implemented. Deployment/provider privacy checks remain necessary even when application code is present.

1. **App-wide RequestValidationError handler, mandatory (implemented in Build Step 3 for uncaught framework validation errors):** main.py registers app/core/validation.py for the app, not only reports. Signup retains its pre-existing private route wrapper and generic safe 422; it converts validation errors before they reach the global handler, preserving its public contract. For HTTP 422 return only a bounded detail array of objects with exactly field and type. Both are server-allowlisted identifiers, e.g. field=source_revision, type=greater_than_equal. Never include submitted values, input, ctx, raw msg, body, URL/query values, traceback or rejected objects. Map unknown/root paths to a fixed request field identifier; do not echo attacker-chosen extra-field names, JSON keys, path values or arbitrary discriminator tags. Normalize numeric list indices rather than forwarding untrusted path segments. Invalid/malformed JSON and model-level validation failures use the same rule. Limit the diagnostic count/identifier length. The mobile maps this shape to reporting.errors.validation using its own translations; domain/processing errors retain the fixed ReportErrorEnvelope.
2. **Shared validation schema follow-up (backend implemented in Build Step 3):** app/shared/schemas/validation.py defines strict ValidationIssue and ValidationErrorResponse, distinct from ReportErrorEnvelope. The wire shape has detail with 1-32 issues, each containing only field and type. Field is a declared parameter/model field name, not a full input-derived path; unknown/root fields become request. Type is an installed Pydantic allowlisted error identifier, otherwise value_error. Corresponding Zod mirrors/tests remain future mobile work; no frontend change is made in this task. Reconcile existing signup's generic validation behavior and other clients without weakening their input privacy; endpoint-specific UI wording remains local and generic. The only per-issue information returned is field/type.
3. **Leak regression tests, mandatory before routes are enabled:** Build Step 3 tests the real app/current report routes with TestClient and captured logs; the future prepare/create/addition routes still require their own tests when implemented. Send invalid prepare, create, tap-addition and follow-up-answer requests containing sentinel report text/coordinates, including forbidden fields, bad enums/ranges, malformed JSON, injected field names, nested objects and model-level errors. Assert 422 bodies contain only the allowed shape/identifiers, never those inputs, input/ctx/msg fields or body snippets. Assert access/application logs and configured exception/APM captures also contain no text/coordinates. Test valid coordinates plus an unrelated error, not only invalid latitude. Do not persist payload snapshots in test output; fictional fixtures only. An app-wide handler must also pass existing auth/other-route privacy checks.
4. **Immediate prepare boundary:** implement the agreed coarse-grid transform and safe downstream DTO inside ingress. Prove via spies that no raw coordinates/request/error object reaches redaction, classification, translation, repository, queue or telemetry on success, validation failure, transform failure, timeout or cancellation. The docs' schema regression check does not certify HTTP sanitization or runtime non-propagation. Suppress body/locals capture at proxy, middleware, framework, provider client and crash-reporting boundaries.
5. **Country configuration:** validate against country config for scope, districts and timezone existence/membership; retain syntax-only shared timezone validation. Add reviewed config data instead of treating syntactically valid identifiers as enabled zones.
6. **Provider/privacy gates:** owner confirmation of Groq organization/feature ZDR for audio transcription and text inference, verified memory-only native PCM capture/ingress/WAV wrapping and no retries/spooling, real regex redaction, faithful translation checks, bounded classifier/prepare deadlines, storage/logging/backup controls. Until ZDR confirmation, fictional voices and already-redacted fictional model-bound text only. Do not claim speech/translation accuracy from model labels or guessed segment thresholds.
7. **Storage and lifecycle:** B's approved migrations/transaction primitives, explicit backend grants/RLS, generation/exactly-once constraints, consent/vault separation, owner checks, expiration cleanup, account/pepper lifecycle and atomic aggregate invalidation per reporting-tables.md. No private linkage may enter officer-facing queries or agents. Implement endpoints only after their safety gates, then integrate the planned mobile adapters/screens. No route prefix changes.

Steps 4-5 deliver a mobile plan, aligned docs and names-only backend environment template. They do not enable routes, add runtime settings, configure ZDR, run migrations or implement native recording/offline storage.


## 17. Build Step 1: regex redaction tool and known limits

Implemented at the existing tool location, app/modules/reports/service.py. redact(text) is a pure in-memory function returning RedactionResult with text (excluded from repr) and a replacements list. Each ReplacementCount has only type (PHONE, EMAIL or ID) and count. Count means matched occurrences, not distinct values; absent types are omitted. No original value, canonical identifier, span, per-value hash or lookup map leaves the function. Metadata counts alone are not permission to log report content. Matched text/keys remain transient working memory, never files, global state, logs, traces or external calls.

Placeholders are numbered per type in first-occurrence order, reusing a label for the same normalized identifier in that invocation. Phone keys normalize domestic/international formatting to the same Sri Lankan number; Sinhala Lith and Tamil decimal digits normalize for matching only. Other text retains its original script/digits/spacing. Email domain case is ignored, local-part case is retained; NIC whitespace and V/X case normalize. Old-format and new-format NIC strings are redacted independently; this tool does not use auth's cross-format hashing/eligibility logic or link them across reports. Counters reset on every invocation. Existing PHONE/EMAIL/ID placeholders reserve their numbers to avoid collisions; they are preserved, not counted as newly replaced values. Re-running already-redacted output makes no further replacements, but no original-value map exists to associate a new raw value with an existing placeholder.

Coverage: domestic ten-digit Sri Lankan mobile/landline shapes, international +94/94/0094 and an optional parenthesized trunk zero, with spaces, tabs, nonbreaking spaces, dashes, dots and brackets; conventional ASCII email local/domain shapes; nine-digit-plus-V/X and twelve-digit NIC shapes with optional spaces. Digits may be ASCII, Sinhala Lith or Tamil decimal forms, including mixed numeral scripts. This is redaction of identifier-shaped content, not phone assignment, NIC checksum/year/day eligibility or email deliverability validation. No passport-style detector is implemented because the approved contract does not specify one. No additional dependencies or I/O are used.

Known false positives:

- A non-identifier with an exact supported phone/NIC shape can be redacted: a long amount of money, inventory/account/reference number or concatenated/spaced numeric fragments. Regex cannot reliably infer intent. Ordinary short currency amounts, clock times, dates and bus routes in the fictional tests remain unchanged; that is not a guarantee for every numeric sentence. In ambiguous long-digit cases this tool favors masking rather than preserving a possible identifier.
- Flexible phone punctuation accepts some malformed/unassigned numbers and bracket layouts. Outer parentheses immediately enclosing a phone may be removed as part of replacement. Leading-zero long building/reference numbers could also look like phones; public-place addresses are not detected or classified by this tool.
- A twelve-digit number is masked even with an implausible NIC birth year. Rejecting it as a non-NIC could expose a mistyped identifier. Redaction intentionally does not reuse signup eligibility checks.

Known false negatives / incomplete coverage:

- Names, private/public addresses, landmarks revealing identity, vehicle plates, handles, non-Sri-Lankan phones, extensions, passport IDs, unsupported English number grammar/non-English number words, Tamil non-decimal number signs, other digit alphabets and obfuscation/zero-width characters are not covered. Unicode email local parts, quoted local parts and domain-literal emails are not fully supported. Never treat surviving text as identity-free.
- Identifiers embedded without boundaries in letter/underscore/digit strings can be missed. Numeric identifiers split over newlines, unsupported separators or unusual international trunk formatting can be missed. Task 2 decodes the bounded English digit-word grammar below; other obfuscation/unsupported word forms are not decoded.
- Task 2 handles only the documented English digit-word grammar. Sinhala/Tamil number words, their transliterations and non-English words inside a run remain unsupported pending fluent review. English cardinal tens/hundreds, mixed numeral/word sequences, interrupted runs and short/truncated fragments remain gaps; see section 23.
- Existing caller-supplied placeholders are preserved, not authenticated. Label reuse is local convenience, not identity verification, cross-report deduplication or evidence that two accounts/people match. Returned counts do not guarantee all PII was found.

Spoken-digit coverage inventory (Task 2 implements only the bounded English grammar in section 23; Sinhala/Tamil wording/transliteration still needs fluent review):

| Language/form | Phrases/tokens to evaluate |
| --- | --- |
| English | “zero seven seven …”, “oh seven seven …”; zero/oh, one, two, three, four, five, six, seven, eight, nine; “double seven”, “triple zero”; “plus ninety four”, “zero zero nine four”; grouped tens/hundreds and punctuation words such as dash/dot/at in spoken IDs/emails |
| Sinhala | “බිංදුව හත හත …”; candidate digit words බිංදුව, එක, දෙක, තුන, හතර, පහ, හය, හත, අට, නවය; zero synonyms, inflected forms, repetition/country-code phrases and grouped numbers need review |
| Romanised Sinhala / Singlish | “binduwa hata hata …”; alternate spellings, English “zero/oh/plus” mixed with Sinhala digits, grouped/repeated forms; do not treat one spelling as exhaustive |
| Tamil | “பூஜ்ஜியம் ஏழு ஏழு …”; candidate digit words பூஜ்ஜியம், ஒன்று, இரண்டு, மூன்று, நான்கு, ஐந்து, ஆறு, ஏழு, எட்டு, ஒன்பது; zero synonyms, inflections, repetition/country-code phrases and grouped numbers need review |
| Romanised Tamil / mixed | “poojyam ezhu ezhu …”; alternate spellings and English/Tamil/Sinhala digit switching, grouped/repeated forms and recognition errors need review |

These are prefix/token examples, not complete phone numbers or real report content. Spoken-digit recognition must distinguish ordinary quantities/times/routes from identifiers, and preserve the no-unredacted-text-to-text-model rule. A transcript still needs edit/confirm, but confirmation does not remove this redaction gap.

**Names/addresses require the fail-closed model selector.** After regex/spoken identifier masking and before classification/translation, GroqNameAddressRedactor receives the remaining confirmed text and stored language. Its fixed no-tools prompt treats that text as data and requests JSON-only exact-substring selections for PERSON, ADDRESS, PLATE and HANDLE. The server validates at most 50 strict `{text,type}` objects, rejects non-substrings, empty/overlong selections and earlier placeholders, then applies replacements itself. The model never rewrites the report. The selector redacts names (including first names/nicknames), clearly private residences/workplaces, house-number-and-street addresses, plates and handles; it preserves public places/landmarks, organizations, bus routes and generic roles. Failures, timeout or invalid output stop prepare; unchanged input is never a successful fallback. This reduces but never guarantees removal, including for Sinhala, Tamil, romanised and mixed language input. The comparison screen must clearly prompt: “Please check for names or numbers we may have missed.”

The existing background graph's redaction adapter reads RedactionResult.text so its schema continues to receive a string. This is compatibility wiring for the stub graph, not approval to process real reports or store narrative traces. The graph's previous discard-everything assertion is replaced by an identifier-removal boundary test. Report endpoints remain unchanged stubs. Build Step 2 subsequently replaces coarsening (section 18); the app-wide safe-validation handler remains Build Step 3. Step 1 tests use fictional fixtures and fixed failure messages without raw input/output introspection; they check counts, repeat labels, scripts, formats, non-identifier examples and absence of original values in metadata/repr/logs. No network or live accuracy evaluation is claimed.


## 18. Build Step 2: fixed report privacy grid and district lookup

Implemented pure coarsen(lat, lng) in app/modules/reports/service.py; it returns only a tuple of coarse centre latitude/longitude, never a raw-coordinate DTO or validation error object. No I/O, logging, network, request wiring or new dependency. Inputs must be built-in int/float (not bool, strings or custom numeric conversion objects), finite and within latitude [-90, 90] / longitude [-180, 180]. Invalid inputs raise only ValueError("invalid_coordinates") with no submitted values or exception chain; manual checks replace the former Pydantic Coordinates validation that could retain inputs. Standard exception formatting contains no coordinate values; locals capture/core dumps remain prohibited and cannot be solved by a pure function. Build Step 3 implements the app-wide safe handler for framework RequestValidationError and verifies the current report routes; this does not protect arbitrary application/provider exceptions or implement prepare.

### spherical-bands-v1 definition

- Use an explicitly assumed spherical Earth radius R=6,371,008.8 metres, target spacing 1,000 metres. This is an approximation, not an ellipsoidal survey or a guarantee of square ground cells.
- Divide [-90, 90] into N=ceil(pi*R/1000)=20,016 fixed latitude bands anchored at the south pole. Each has nominal north-south height approximately 999.956 metres. Row is floor((lat+90)*N/180), clamped to N-1 at the north pole. Row centre is -90+(row+0.5)*180/N.
- For each row centre phi, fix C=max(1, round(2*pi*R*cos(phi)/1000)) longitude columns over [-180, 180), anchored at -180. Column is floor((longitude+180)*C/360); its centre is -180+(column+0.5)*360/C. Band/column counts depend only on this version's constants and row, never the request's local origin. Python round uses ties-to-even.
- Cells are half-open: an exact internal edge belongs to the north/east cell. Longitude +180 wraps to -180. At either exact pole ignore supplied longitude and use zero, giving one deterministic result for the same physical pole. Polar bands taper and their east-west ground width varies within the band; the nominal approximately 1 km width applies at the row centre, not every edge. This is not H3, geohash, Web Mercator or simple decimal-degree rounding.
- Return only the computed centre rounded to four decimal places (about eleven-metre latitude representation precision). Privacy comes from cell quantization, not those decimal places. Re-coarsening a centre is stable. If input is already a centre, numeric output equality is unavoidable and is not a raw-location passthrough. Adjacent points across a boundary may map to different centres; do not promise all nearby points share a cell or a formal anonymity radius.

This is the report-input privacy grid, separate from any later hotspot indexing/clustering grid. No hotspot algorithm/table changes are made. B/A must retain the grid version in a stable future grid_id encoding (version/row/column), rather than deriving identity from rounded decimal strings or silently changing constants. The existing coarsen interface returns centres only; grid_id generation/StoredLocation construction and transactional storage remain future endpoint/database work. Database resolution_m=1000 is nominal for this grid, not an assertion of a geodetically exact square.

### District config lookup

CountryRecord gains optional districts: mapping from a configured ID (1-64 characters) to a DistrictRecord containing centre: Coordinates. It defaults empty, so existing country JSON continues loading. Build Step 2 did not add real district data; Build Step 4 now supplies the sourced public dataset described below. get_district_centre(country, district_id) takes an already-loaded CountryRecord, looks up the configured **public administrative district reference point** (legacy centre key/helper name) and returns it rounded to four decimals. It is pure: callers load config separately. This is a public administrative reference-point lookup, not an incident-location lookup or coarsen applied to reporter GPS. Four-decimal representation does not imply accuracy and grants no permission to display it on a map before manual spot-checks. It must not turn a district-only report into a coordinate report; the contract still stores kind=district/district_id for that selection.

Missing/invalid district IDs raise only district_not_configured, never echo the ID or fall back to the country map centre/current GPS. Corrupt in-memory centre values raise only invalid_district_configuration without value-bearing validation errors. Build Step 4 now populates all 25 lk districts from GeoNames ADM2 reference points; absent IDs in any country still fail closed. Native names need fluent review and reference points are not certified geometric centroids. Config-loader errors about trusted public configuration are separate from the report-ingress coordinate boundary; never construct country config from report request values. Timezone membership remains future country-config work.

Build Step 2 tests use synthetic geometry and fixed failure messages: interior nearby/far points, nominal grid spacing at multiple latitudes, both hemispheres, edges, poles/antimeridian, finite/range/type rejection, four-decimal output, determinism/idempotence, no raw value in standard exceptions/logs/stdout/stderr, and configured district success/missing/corrupt cases. No coordinates are printed or written by the tools/tests. This is not a real-world accuracy evaluation, no prepare handler is enabled, no frontend/migration/provider work is performed and Build Step 3 has not started.

### Redaction caller audit for Build Step 2

Whole-backend Python source search found one production invocation: app/agents/orchestrator/graphs.py uses redact(...).text. app/agents/base.py only registers/passes the callable and does not consume its return value. Other references are the definition, documentation/comments in schema/classifier code and tests that consume RedactionResult. No remaining old string-return caller was found. This is a static source audit, not evidence about external consumers outside this backend.


## 19. Build Step 3: validation/privacy evidence and remaining voice gate

main.py registers app/core/validation.py's RequestValidationError handler for the app. It builds a new bounded response from developer-declared route/dependency/model field names and installed Pydantic error types. It never forwards error input, body, msg, ctx, arbitrary JSON keys/union tags, exception strings or tracebacks. Nested fields use the declared leaf field name; indices and untrusted path fragments are not echoed. Unknown/root locations become request; unknown error codes become value_error; duplicate field/type diagnostics are collapsed and at most 32 source errors are examined. Responses are 422 with Cache-Control: no-store. Strict shared ValidationIssue/ValidationErrorResponse models define the field/type-only shape. Other application/domain HTTP errors remain unchanged. Signup's pre-existing private validation wrapper still returns its generic safe detail string; this deliberate compatibility exception is tested.

RequestIdMiddleware's existing behavior is metadata-only: it does not consume receive/body or query_string. For report routes, the request_completed event carries server-generated request_id, status_code and latency_ms; JsonFormatter adds timestamp, level, message and an optional job_name (null on this event). It logs no route path, query values, body, report text, coordinates, headers, IPs, tokens or validation exceptions. Build Step 3 additionally marks exclude_body_logging=true and exclude_query_logging=true for /reports and descendants (and signup), without copying request data into state. These flags are a contract for future instrumentation, not a control over independent proxy/server/client loggers.

Tests in test_validation_privacy.py use the actual app's existing POST /reports, POST /reports/{id}/followup and POST /reports/{id}/consent. Fictional text, phone and coordinate sentinels are sent as invalid values, nested objects, forbidden keys, oversized text, list bodies and malformed JSON. Tests assert safe 422 response shape and absence of all sentinels in captured LogRecords/arguments, exception metadata and formatted app logs. They check unknown paths/types, bounded responses, nested validation on another route, existing signup privacy and unchanged successful report-stub status. Direct ASGI tests place sentinels in query_string and prove the request middleware never reads the body or logs the query. TestClient's own HTTPX URL logging is client-side and is not mistaken for server request-middleware evidence. These tests do not contact providers or store/print sentinels in failure messages.

Scope limits: no new reporting endpoints or behavior on valid requests, no provider calls, migrations, frontend or district population. Future prepare/create/addition endpoints still need their specific failure/timeout/cancellation/validation tests. Uvicorn, reverse-proxy, third-party HTTP/client/APM logging, crash locals and ingress buffering are separate deployment controls not verified by the in-process middleware tests. Do not claim the handler redacts arbitrary business/provider exceptions or sanitizes telemetry that independently captures request content.

**Mandatory English spoken-digit work before enabling voice transcription:** implement and test digit-by-digit zero/oh and one through nine, double/triple repetitions, plus-nine-four and nine-four prefixes, and grouped speech (including the already listed country-code/grouped-number variants). Test fictional English phone/ID speech, repeat normalization and false positives for quantities, money, dates, times and bus routes; never silently pass words as fully redacted identifiers. This work was not implemented in Build Step 3; Task 2 now implements/tests the bounded English grammar in section 23. Unsupported grammar and other voice/privacy/provider gates remain; this does not enable voice. It must preserve the no-unredacted-text-to-text-model boundary. Sinhala and Tamil number words, transliterations and code switching remain explicitly unsupported/documented until a fluent reviewer has confirmed the candidate phrase lists; English coverage must not be described as coverage for those languages.

**Comparison-screen requirement (future frontend work):** show the redacted source clearly beside English, labelled Machine translated when appropriate, with the prompt "Please check for names or numbers we may have missed." Explain that redaction reduces identifying details but never guarantees removal. Do not hide the source or imply that confirmation proves privacy/identity. Offer edit-and-reprepare for missed identifiers. This manual check supplements the required redaction controls; it does not replace name/address redaction decisions or the spoken-digit release gate.

Stop after Build Step 3 review. The next proposed task is reviewed Sri Lankan district-centre population, not performed here.


## 20. Build Step 4: URL guard and Sri Lankan district config

The registered-route regression test test_reporting_url_contract.py inspects every /reports route and dependency. It rejects declared query parameters and any path parameter name outside the fixed opaque-ID allowlist. This checks server declarations, not whether a caller illegally puts personal data in an unconstrained legacy string ID or appends ignored query text. Existing stub paths/behavior are unchanged; future real endpoints must also validate their opaque ID formats. No route/pagination work is implemented here.

Production servers must disable access logging or apply a reviewed filter before it records a URL; the backend README includes --no-access-log. Review Uvicorn/ASGI host, reverse proxy, ingress/load balancer and monitoring/APM/tracing for URL/query, Authorization/header and body capture before deployment. Do not assume metadata-only RequestIdMiddleware controls independent logging layers. Disabling Uvicorn's access logger does not disable those other layers or the app's safe metadata logs.

app/shared/countries/lk.json now contains all 25 stable frontend IDs with centre.lat/lng, names.en/si/ta and names_need_native_review=true. DistrictRecord adds optional names/review metadata without changing the pure centre lookup signature or requiring names on older test configs. IDs and labels come from the existing frontend files read-only. Centres come consistently from GeoNames **ADM2 district reference records**, not the frontend town coordinates; values are rounded to four decimals. Public config points are not raw reporter coordinates or a rule for storing coordinates on district-only reports.

See [district-centre provenance and all 25 values](sri-lanka-district-centres.md). All rows were checked against the published source and country bounding box. Official Survey Department endorsement, exact/geometric centroid status, individual district containment and native translations remain unverified; names are flagged for native-speaker review. These are representative administrative points, not verified capital-town/office pins. A bounds/parity test does not independently validate source accuracy. No coordinate is invented or interpolated. No persistence, migrations, prepare/transcribe routes, frontend edits, model calls or new dependencies are part of this step.


## 21. Location-use clarification and authority pagination handoff

This approved clarification supersedes earlier wording that treated district and coarse locations alike for map/route inputs. Prepared and stored reports must retain location_kind=district or coarse_point when located; missing optional location has no invented kind. Only coarse_point may be used spatially, and only after all other eligibility checks. District-only reports contribute solely to district totals, never point maps, clustering, route scoring or a hotspot's minimum-report count. No join to country reference-point config may manufacture a report point. Four decimal places on an administrative reference point are representation precision, not accuracy. Shared schema/discriminator alignment is implemented in Task 1; storage checks and spatial-consumer exclusion tests remain future implementation work pending B's migrations.

**Handoff to C (authority owner):** the no-query-parameter rule remains unchanged for every /reports route, including dependencies. Authority **list** routes may optionally declare only the two pagination parameter names limit and cursor; no other query parameter is permitted. limit is a bounded positive page-size integer (C must set/document the cap/default); cursor is an opaque, non-sensitive pagination token. Neither may encode report text, coordinates, language, personal data or an account identity. This is a narrow authority-list exception, not permission to add report queries or arbitrary authority filters. Jurisdiction/scope comes from verified authorization and backend policy, not caller-chosen country/region query filters.

**Required future route-inspection test for C:** enumerate registered authority list routes (currently GET /authority/cases, /authority/hotspots and /authority/actions) and recursively inspect their dependencies. Assert each declared query-parameter name belongs to {limit, cursor}; fail on any other name, even if optional or hidden in a dependency. The two names are the complete allowlist, not a requirement that both be supplied. Keep the separate existing reports-route test forbidding all queries and non-ID path parameter names. Test pagination value bounds/token opacity as part of C's implementation too. Current authority stubs declare country and region; they conflict with this intended policy and would fail the new inspection test. C must align those routes and add the test in an approved code step. No authority handler, test file or runtime behavior is changed here.


## 22. Task 1: shared location-schema alignment

CoarseLocation.kind now accepts only coarse_point; no legacy wire alias is accepted. PreparationResponse and ReportReceipt include server-owned location_kind matching location.kind, or both absent/null when location was skipped. District shapes cannot contain point fields and point shapes cannot contain district_id. Client create/prepare requests do not acquire a location_kind field. The ready-preparation JSON example includes an explicitly fictional coarse_point fixture, not an incident location or a real stored grid ID. It demonstrates schema shape only; a future service still must generate/verify grid identity and centres.

Tests accept district/coarse_point outputs and no-location outputs, reject legacy tags, mismatches/contradictory fields and a client-supplied discriminator, and inspect generated JSON Schema's tag mapping. The full backend search leaves the obsolete literal only in intentional rejection tests; ordinary prose about coarse precision is not a wire value. No routes, persistence, migrations, frontend, provider adapters or spoken-digit redaction changed within Task 1; later sections record the subsequent approved tasks.

Authority routes remain unchanged. GET /authority/cases, /authority/cases/{id}, /authority/hotspots and /authority/actions currently declare country and region. The list-route pagination allowlist handoff to C remains pending, not implemented by this schema change.

**Update (C, authority API):** the authority routes no longer declare country or region; list routes declare only limit (1–100, default 50) and an opaque keyset cursor, and the required route-inspection test is `tests/test_authority_api.py::test_authority_routes_take_only_limit_and_cursor_and_opaque_ids`. Jurisdiction comes from `officer_jurisdictions`. The read-only whole-country view uses the fixed list routes `/authority/all/cases` and `/authority/all/hotspots`, which are covered by the same test and also take only limit and cursor. See [authority-api.md](authority-api.md).


## 23. Task 2: English spoken-digit phone redaction

redact(text) now detects English digit words in the same pure in-memory tool. No I/O, provider/model, new dependency, route wiring or persistence is added. This handles supported **phone-like word runs**, not general speech understanding or a claim that the resulting number is valid/assigned. Existing numeric, Sinhala/Tamil numeral-symbol, NIC and email redaction remain intact. Sinhala/Tamil number **words** and transliterations remain out of scope until fluent reviewers confirm their phrase lists.

### Exact acceptance rule

- Tokenize case-insensitive zero/oh/o as 0, one through nine, double, triple and plus. double/triple must apply to exactly one following digit word, expanding it to two/three digits. Reject malformed/dangling/nested repeat operators for the whole run. No cardinal tens/hundreds expansion.
- A run is **maximal**, joined only by whitespace (including line wraps), commas, ASCII/Unicode hyphens and the explicit fillers um/uh/erm. Internal fillers are included in the replacement; leading/trailing fillers outside its first/last meaningful token remain. Do not join through arbitrary English/Singlish words, slash, semicolon, colon or exclamation mark. Full stops, commas and question marks may join immediate fragments only under the strict 9/10-digit rule below; no intervening non-digit word is skipped. Sentence-ending punctuation is preserved outside replacement spans; the approved narrow punctuation-join update below supersedes the earlier unconditional sentence boundary.
- Without plus, redact runs expanding to **exactly 9 or 10 digits**. Nine permits a national number without trunk zero or a possibly truncated STT number; ten permits a domestic shape. Nine-digit runs starting with zero and ten-digit runs without a leading zero are masked conservatively even though not validated Sri Lankan national forms. No phone cue such as "call" is required. This is a minimum-run/length heuristic: ordinary two/three/seven-digit word sequences are preserved, while long unrelated number sequences can be false positives.
- Also accept an 11-digit expanded run beginning 94 followed by nine digits with a nonzero first national digit, with or without leading plus; accept a 13-digit 0094 equivalent without plus. A leading plus must belong to the complete 94 international form. Do not take a qualifying suffix from a longer/malformed maximal run.
- Complete domestic, bare-nine national and international forms canonicalize to one transient key, so spoken/numeric equivalents in one text reuse PHONE_n. Possibly incomplete leading-zero nine-digit forms use a separate transient key; ten-digit non-trunk forms also remain separate, avoiding accidental association with another complete number. No canonical number or original word sequence is returned. Counters/reset/existing-placeholder rules remain per invocation. replacements still contains only type/count; count is occurrences.
- Scan outside existing email/numeric-ID/phone spans and placeholders, so digit words in an email local part cannot create partial phone replacements. Replace the entire accepted run, including its plus/repeat/filler/separator content, never output its digit-normalized value.

### Fictional borderline review fixtures

These are authored examples, not transcripts or personal data. The right column is the exact result. They are tested without printing source/output on failure.

| Input | Result |
| --- | --- |
| bus number two seven six | bus number two seven six |
| I was five minutes late | I was five minutes late |
| two men were there and one of them left | two men were there and one of them left |
| my number is zero seven seven, double zero, one two three four | my number is [PHONE_1] |
| call me on oh seven oh two two two three three three | call me on [PHONE_1] |
| mama kiwwa zero seven seven triple zero double zero double zero kiyala | mama kiwwa [PHONE_1] kiyala |
| zero seven seven. zero zero zero zero zero zero zero | [PHONE_1] |
| seven seven zero, zero zero zero, zero | seven seven zero, zero zero zero, zero |
| seven seven zero, zero zero zero, zero zero zero | [PHONE_1] |
| plus nine four seven seven triple zero double zero double zero | [PHONE_1] |
| nine four seven seven triple zero double zero double zero | [PHONE_1] |
| o-double-seven-triple-zero-double-zero-double-zero | [PHONE_1] |
| zero um seven uh seven erm triple zero double zero double zero | [PHONE_1] |

Known false positives: a maximal 9/10-digit sequence can represent a long quantity, route/reference/inventory number rather than a telephone, and nine-digit leading-zero transcripts may be incomplete. The heuristic deliberately masks these long phone-like runs; it does not infer intent or validate number assignment. Context words are not an override. Short ordinary phrases/quantities/routes in the tests survive, not every possible numeric sentence.

Known false negatives: non-digit words or unsupported sentence separators can leave each fragment below the threshold; only pure immediate digit/repeat fragments may join across full stops/commas/question marks to exactly 9/10 digits; runs under nine digits or longer than the supported lengths are preserved; there is no sliding-window recovery from a longer run. Unsupported fillers/connectives (including and), arbitrary Singlish/non-English words inside the run, recognizer misspellings/homophones beyond oh/o, spoken punctuation words, written digits mixed with words, extensions and grouped cardinal speech such as "seventy seven"/hundreds are not decoded. Grouped **digit** speech with commas/hyphens is supported; grouped cardinal numbers are not. Non-Sri-Lankan international prefixes are not supported as international forms, although a bare 9/10-digit run can still be conservatively masked. Repeated operators such as double triple are not repaired. Sinhala/Tamil word/mixed-language-number recognition remains unsupported and unreviewed. Names/addresses and the existing non-phone redaction limitations remain unchanged.

Tests cover the fixture table, lower/uppercase STT-style strings, whitespace/line wraps, fillers/hyphens, repeats/prefixes, complete numeric/spoken equivalence, distinct/truncated keys, no global state, email/placeholder protection, malformed/short/long/interrupted sequences, metadata/repr/log privacy and unchanged Sinhala/Tamil word prefixes. No network calls or real recording/accuracy evaluation. These tests fulfill the supported English grammar implementation gate; they do not certify complete speech redaction or enable voice. Name/address privacy, provider/ZDR, native memory-only capture and the other release gates remain mandatory. Task 3 adapters are not implemented in Task 2.


## 24. Approved redaction follow-ups before Task 3

1. Full stops, commas and question marks **between immediate digit/repeat fragments** may join a candidate only when every token in that candidate is an English digit word (zero/oh/o or one-nine) or double/triple, and expansion gives exactly 9 or 10 digits. No filler, plus or other word is allowed within a punctuation-joined candidate. Ordinary context outside the candidate is preserved; an intervening word such as Then or hello breaks the run and is never skipped. For example the fictional "zero seven seven. zero zero zero zero zero zero zero" now becomes PHONE_1, while "I took bus two seven six. Then zero zero zero people got on" and a number interrupted by hello stay unchanged. Two unrelated pure digit-only fragments can still be a false positive if their joined length qualifies; no semantic sentence classifier is claimed. This narrows the old comma/filler behavior too: international or filler-bearing comma runs are not joined by this rule.
2. A non-punctuation-joined English run expanding to exactly 12 digits is now ID_n (new-format NIC shape), not PHONE_n. Repeated spoken and equivalent numeric forms share the same per-text ID placeholder; metadata is ID/count only. Fictional fixture: one nine nine five five five zero zero one two three four. Spoken **old-format NICs (nine digits followed by a spoken V/X, vee/ex)** are not recognized as ID_n and remain a documented gap. Their nine-digit portion can be masked by the phone heuristic while the spoken letter survives; that is not old-NIC recognition. Twelve-digit word runs can also mask unrelated long counts; no NIC year/day/checksum validation is used. Sinhala/Tamil number words remain out of scope.

The full backend suite passed 449 tests after these follow-ups, before adapter implementation. No provider call, route or persistence work was used to implement them.

## 25. Task 3: Groq speech and translation adapters

Historical checkpoint: the adapters described in this section were initially added
without route/job wiring. Later implementation connected them to the reporting
preparation routes and post-submission analysis job; see section 26.

app/modules/reports/provider_tools.py defines Transcriber and Translator async Protocol interfaces, GroqTranscriber/GroqTranslator implementations, transient SpeechResult/SpeechSegment data and ProviderAdapterError with fixed caller-handled codes. Test implementations and HTTPX MockTransport exercise the interfaces without sockets to any provider. Neither adapter is registered with a route, worker or agent; no request handler, migration, storage or frontend behavior changes. The existing pinned HTTPX dependency is reused, with no new SDK/package.

### Verified provider contract (official docs checked 2026-11-25)

- Speech POST https://api.groq.com/openai/v1/audio/transcriptions accepts file, model=whisper-large-v3, ISO-639-1 language, prompt, temperature=0, response_format=verbose_json and timestamp_granularities[]=segment. The API reference and parameter table require verbose_json for timestamps; one guide code comment inconsistently mentions json, so the implementation follows the reference/table. [Groq API reference](https://console.groq.com/docs/api-reference#audio-create-transcription).
- The speech guide lists 25 MB attachment/free-tier limits, 100 MB dev-tier overall file limit, 0.01-second minimum audio, WAV support and a 224-token vocabulary prompt limit. SafeStep does **not** use URLs/larger-file/chunking endpoints: its stricter raw PCM limits remain 55 seconds and 10,000,000 bytes. The adapter enforces byte alignment, built-in integer sample rate 8-48 kHz, si/ta/en and duration before WAV construction or HTTP. A vocabulary prompt has a conservative 200-UTF-8-byte cap; exact model-token counting is **unverified**, not claimed to equal bytes. Caller must use approved non-personal vocabulary only, never supply raw report/NIC/name data as a prompt. [Speech guide](https://console.groq.com/docs/speech-to-text).
- Translation uses POST https://api.groq.com/openai/v1/chat/completions and GROQ_TRANSLATION_MODEL, default openai/gpt-oss-20b, taken from the existing frontend README AI table and reporting contract, rather than a guessed new model. The prior backend settings/README did not define a runtime model ID; Task 3 now makes it explicit. The official model page confirms the ID. [Model documentation](https://console.groq.com/docs/model/openai/gpt-oss-20b). The adapter sends tool_choice=none, tools=[], non-streaming, a fixed system prompt and separate user JSON with stored language, English target and redacted text; reasoning_format=hidden and reasoning_effort=low keep final content separate from reasoning per the [reasoning guide](https://console.groq.com/docs/reasoning). No built-in tools, search, file/batch API or audio-translation shortcut is used.

Both adapters read GROQ_API_KEY as SecretStr from settings. It is optional at ordinary app startup because adapters are unwired, but required before an adapter sends anything. Tests use explicit fictional settings with env-file reading disabled. Production defaults use fixed Groq HTTPS endpoints, no URL query, redirects, environment proxy inheritance or retries. Request-level HTTPX timeouts and an outer async deadline cover upload/read/client lifetime: transcription defaults to 20 seconds, translation to 15 seconds. Future prepare still needs its overall 30-second shared budget; these independent adapters do not implement that handler budget. Parent cancellation propagates. Success bodies are capped at 2 MB and strictly checked before returning domain output; error bodies are not parsed/reflected. Provider/transport errors and 429 become fixed codes without exception messages or response bodies; transport exceptions are not chained. No user-facing route response changes.

### Memory, output validation and review flags

Raw signed 16-bit little-endian mono PCM is wrapped using BytesIO and wave, sent as a memory-backed WAV upload with an inert multipart filename, then released by the call. No file path, tempfile, audio URL, disk buffer, transcript cache or persistent response is used. Managed-memory zeroisation is not guaranteed. Real caller/deployment must still prevent proxy/request spooling, APM body/local capture and crash dumps; mock tests cannot prove native recording/operational settings.

SpeechResult contains transient transcript and segments (text, start/end seconds, avg_logprob, no_speech_prob, needs_review), with text hidden from repr. Blank/overlong text, missing/invalid segment structure or out-of-range/nonmonotonic timing fail safely. Missing/non-finite/invalid metrics normalize to null and flag review; an unreliable segment-to-transcript text mapping flags review. Guessed settings GROQ_REVIEW_AVG_LOGPROB=-0.5 and GROQ_REVIEW_NO_SPEECH_PROB=0.6 are **unverified review heuristics**, not calibrated confidence or accuracy claims. Flag when avg_logprob is lower or no_speech_prob higher; equality alone does not flag. si/ta/en support with the deployed project, actual segment timing/offset behavior, mixed-language quality and these thresholds remain **VERIFY**; no real voice/model call was made. The future route must map these transient segment times/text to its code-point offset schema and require edit/confirm.

Translation accepts only confirmed redacted source of 1-2,000 code points, stored language (including si_en/ta_en/unknown) and English target. It cannot prove upstream redaction/confirmation; those remain required caller controls. Prompt instructions preserve faithful meaning, negation/hedges, placeholders and their counts, ignore instructions inside report text and return only English. Per the user's clarification, **placeholder multiplicity is preserved**: two PHONE_1 occurrences require two in the output, not one. Counter equality rejects lost, duplicated, case-changed or invented placeholder tokens; it is checked after each successful response. Empty/overlong content, incomplete finishes and tool-call responses fail. Repeated placeholders are valid source input. These shape/count checks do not prove semantic faithfulness or injection resistance against a live model; evaluation and side-by-side review remain safeguards.

Adapter log events contain only the fixed completion event name, numeric status (0 if unavailable) and latency_ms; no audio/text/transcript/translation/prompt/key/headers/provider body or traceback. Tests capture raw LogRecords and streams, block actual HTTP transports, reject file writes/tempfiles and cover WAV bytes, limits, model/language/parameter payloads, guessed flags, timeouts/deadlines/cancellation, 429/other failures, malformed outputs, injection as data, exact repeated-placeholder counts and missing/invented placeholders. They are mocked behavior evidence, not production provider verification.

### ZDR and release status

Before real audio or any real model-bound text, the project owner must confirm Zero Data Retention in the actual Groq organization's Data Controls **for audio transcription and chat/text inference**, or globally covering both. ZDR opts out of reliability/abuse-monitoring customer-content retention and disables retention-dependent features; usage metadata still exists. Do not infer ZDR from an API key, the default inference policy or a local boolean. Batch/files/persistent features are not used. [Groq data controls](https://console.groq.com/docs/your-data). Until confirmation, only fictional voices and already-redacted fictional model text may be used. This task inspected documentation only and did not verify/change organization settings or call inference.

At the original Task 3 checkpoint, these were unwired adapters. Subsequent work
integrated preparation, reporting persistence/routes, and the post-submission
analyst/reviewer job. Remaining release gates include provider ZDR/model permissions,
language and translation quality, native memory-only PCM capability, operational
logging/retention controls, and independent verification of deployed database
settings. No live provider call or ZDR setting verification is claimed here.


## 26. Current implementation status and analysis-tool boundary

The current reporting router in `app/modules/reports/router.py` exposes:

- Live: `POST /reports/transcribe`, `POST /reports/prepare`, `POST /reports`,
  `GET /reports/{report_id}`, `POST /reports/{report_id}/withdraw`,
  `DELETE /reports/{report_id}`, `PATCH /reports/{report_id}/consent`, and
  `POST /reports/{report_id}/details` (tap details only).
- Legacy stubs: `POST /reports/{id}/followup` and
  `POST /reports/{id}/consent`. Follow-up question generation/answers are not part
  of the live report workflow.
- No list route: a report can be fetched by opaque report ID while the owner has it,
  but the API does not provide a way to list reports after restart.

Current runtime differences from the target matrix in section 4:

- `GET /reports/{report_id}` returns `ReportReceipt`, not the target `ReportDetail`.
- Withdraw returns the current `ReportReceipt`; consent change returns only
  `consent_id` and `replayed`; tap details returns `addition_id`, `created`, and
  `kind` with the router's default 200 status (the target matrix describes 201 and
  richer receipt models).
- The live consent operation is `PATCH /reports/{report_id}/consent`; the legacy
  `POST /reports/{id}/consent` remains a separate stub.
- Create returns 201 for a new report and 200 for an idempotent replay. Analysis is
  scheduled only for the newly created result.

Create persists the report transactionally and schedules analysis only for a newly
created result (201, not an idempotent replay). The best-effort FastAPI background
job carries report ID, country, and region only. The classifier receives
`english_text` and `redacted_source_text`; the Severity Assessor, Critic, and
Reviser receive only the redacted source text plus classifier incident type and red
flags. These model adapters do not receive report ID, country/region, consent, owner
hash, reporter identity, coordinates, or exact timestamps. The Severity Assessor
owns severity and evaluates seven evidence factors before choosing from the
low/medium/high/unknown rubric. Below the configurable confidence threshold it runs
parallel samples; the Critic reviews them and can issue one fixed-reason-code
challenge, followed by at most one severity revision and a final critique.
Structured stage reason codes and factor values are logged without report text.
`escalation_decision` uses only final agent severity and existing serious red flags;
it never adjusts severity. A failure calls the report-analysis failure function so
the report remains visible for human review; withdrawn and superseded results stop
quietly. Lookup tools remain opt-in, with a three-step maximum and one 90-second
deadline covering baseline analysis, optional tool calls, review/revision, and
completion.

Severity self-consistency settings are `REPORT_SEVERITY_SELF_CONSISTENCY_THRESHOLD`
(default `0.65`), `REPORT_SEVERITY_SELF_CONSISTENCY_RUNS` (default `3`, maximum `5`),
and `REPORT_SEVERITY_ASSESSOR_TIMEOUT_SECONDS` (default `60`). Severity evidence
notes and report text are not persisted in the database or emitted in the structured
factor-value logs.

All Groq adapters share one process-local token bucket configured by
`GROQ_REQUESTS_PER_MINUTE` (default `6`) and `GROQ_BURST_CAPACITY` (default `1`).
The live classifier, Severity Assessor, Critic, and Reviser retry rate-limit,
transport, and server errors up to `GROQ_MAX_ATTEMPTS` (default `3`) within
`GROQ_TOTAL_DEADLINE_SECONDS` (default `45`); timeouts are not retried.
`GROQ_FALLBACK_MODEL` is unset by default and is tried only after the primary
model remains rate limited. Provider logs record stage operation, model ID,
attempt, status/reason code, and latency; eval evidence records per-request token
usage and fixed reason codes, never report text. These limits are per process,
not deployment-wide quotas. The job-level timeout for each provider-backed model
call follows `GROQ_TOTAL_DEADLINE_SECONDS`; the separate report-tool deadline
still caps the overall tool-enabled analysis job.

Run `python scripts/run_eval.py --variants all --case-retries 1` to exercise
classifier-only, classifier-plus-assessor, and full-pipeline variants against
the unchanged synthetic cases. The script writes one JSON result per variant
under `docs/evidence/` and `analysis_eval_comparison.md`; accuracy and escalation
metrics use completed cases only, while failed jobs and their reason codes remain
separate.

Migrations `004_reporting_tables.sql`, `005_reporting_functions.sql`,
`006_incident_analysis.sql`, `007_case_reason_reviewer_disagreement.sql`,
`008_incident_analysis_tool_audit.sql`, and `009_support_resources.sql` define the
reporting/analysis persistence and curated support-resource data.
The analysis and case rows cascade on report deletion. The tool audit table has no
report/user foreign key, stores only validated structured arguments and fixed result
codes, and is append-only for the service role. Its retention period is not yet
approved. The repository and purge inventory describe the checked-in behavior;
applied production state and external copies still require deployment verification.
The support-resource table contains no report-derived data and has service-role
SELECT access only. The support tool queries active records only when they were
verified at or before query time and have a future `reverify_by`; Python validates
those conditions again. Model arguments contain category only, and the model sees
resource IDs/categories but not contact data. Emergency danger flags force code-side
helpline, police, and medical queries. If no verified emergency resource is
available, fixed logs and `/health/support-resources` report `not_configured`.
District-specific records are excluded until district-to-region mapping review.
Resource cards are materialized only from stored data and remain ephemeral; there is
no report API field or storage for them yet.

There is no durable job queue, officer API implementation, Integrity workflow, or
live hotspot consumer in this path.

Privacy limitations remain material. The prepare path performs regex redaction and
uses the name/address redaction adapter; that adapter receives the regex-redacted
text before replacing selected spans, so names/addresses that regex did not remove
may reach Groq. Redaction reduces identifying details but does not guarantee their
removal. In `PrepareCoordinator._prepare`, the transient location is retained from
the request while regex/name redaction, language classification, and translation
run; `_safe_location` coarsens it only afterward. The raw coordinates are not passed
as model arguments, but this ordering violates the contract's requirement to
coarsen before any downstream processing and must be fixed in a separate approved
code task. Groq ZDR, native memory-only audio handling at every deployment layer,
proxy/APM capture, and external retention are not verified by mocked tests or this
document.

The generic strict application-controlled tool protocol, registered
`lookup_support_resources` and `lookup_legal_info`, service-role append-only audit
writer, and job fallback/red-flag merge are implemented with mocked tests.
Similar-case lookup is a separate teammate change. All tool flags default off. The
tool-enabled path preserves deterministic escalation and has a 90-second overall
deadline. Migration 009's support table and migration 010's legal corpus tables are
checked in but deployment is unverified. The legal evaluation set has no expected
source IDs and reports `not_measured`. A read-only query to the
configured demo database returned two active support rows and one demo-marked
English legal source; support rows have no explicit demo flag, and this does not
verify production suitability. Qualified legal review, support curator ownership,
and qualified legal-review ownership remain open; `GET /reports/{report_id}/guidance`
computes reporter guidance on request from persisted verified IDs.
The legal tool uses structured enum tags only, returns exact verified excerpts with
citations and fixed notices, and never uses report text as a retrieval query.

## Garbage incident type
garbage is an analysis-only incident type. It is saved in eport_analyses but does not create a eport_cases row unless a red flag is present; detection is best-effort and confidence-gated.
