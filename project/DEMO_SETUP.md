# Incident Analysis Demo Setup

> **DEMO ONLY.** Use an isolated, disposable development database and a test
> traveller account. Do not use these records or this setup with real users.
> The checked-in support contacts are prototype/unverified data, not confirmed
> emergency services. The legal passages generated from `demo-*.json` are
> synthetic examples, explicitly not law or legal advice. The support-card API
> currently has no `demo` field, so it will not label those cards in its JSON.

## Feature flags

The flags are `Settings` fields in [config.py](app/core/config.py). Pydantic
Settings maps each field to the same uppercase environment-variable name.
`AnalysisToolRegistry.enabled_tools` first checks the master flag, then each
tool's own flag ([tool_framework.py](app/agents/incident_analysis/tool_framework.py)).

| Setting | Environment variable | Default | What it gates |
|---|---|---:|---|
| `report_analysis_tools_enabled` | `REPORT_ANALYSIS_TOOLS_ENABLED` | `false` | Master switch. When false, no optional analysis tools are enabled and the job does not create a tool runner. |
| `report_tool_support_resources_enabled` | `REPORT_TOOL_SUPPORT_RESOURCES_ENABLED` | `false` | The registered `lookup_support_resources` tool and its deterministic lookups. Requires the master switch. |
| `report_tool_legal_info_enabled` | `REPORT_TOOL_LEGAL_INFO_ENABLED` | `false` | The registered `lookup_legal_info` tool and its deterministic lookup. Requires the master switch. |
| `report_tool_similar_cases_enabled` | `REPORT_TOOL_SIMILAR_CASES_ENABLED` | `false` | Reserved for similar-case lookup. No such tool is registered, so turning it on does not enable functionality. Keep it off. |

Minimum for both resource cards and legal passages:

```dotenv
REPORT_ANALYSIS_TOOLS_ENABLED=true
REPORT_TOOL_SUPPORT_RESOURCES_ENABLED=true
REPORT_TOOL_LEGAL_INFO_ENABLED=true
REPORT_TOOL_SIMILAR_CASES_ENABLED=false
```

Keep `REPORT_TOOL_SIMILAR_CASES_ENABLED=false`; it is not needed and has no
registered implementation. The three `true` flags only enable lookup code. Data
must be present, active, in scope, and match the report's language and analysis
tags before `GET /reports/{report_id}/guidance` can return it.

These are runner bounds, not feature flags. Their defaults are included so the
demo uses the code's documented limits:

```dotenv
REPORT_ANALYSIS_TOOL_MAX_STEPS=3
REPORT_ANALYSIS_DEADLINE_SECONDS=90
REPORT_ANALYSIS_DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS=10
```

Do not change other application flags for this demo.

## Prerequisites and data

### Runtime and access

- Python environment and dependencies installed from `requirements.txt`.
- A **disposable** Supabase/Postgres project. The API uses `SUPABASE_URL` and
  `SUPABASE_SECRET_KEY`. Apply demo data manually through the Supabase SQL
  Editor; this data is never applied as a migration. Do not use production.
- A test traveller account and its valid `Authorization: Bearer` access token.
  Supply the token at runtime as `SAFE_STEP_TEST_TOKEN`; do not commit it or put
  it in this document.
- `GROQ_API_KEY`, `NIC_HASH_PEPPER`, and `REPORT_OWNER_PEPPER` configured
  privately in `project/.env`. The two peppers must be distinct and at least 32
  characters. Analysis sends the already-redacted demo report to Groq; provider
  ZDR is not verified, so use fictional text only.
- Current `lk` country configuration, including all 25 configured district
  IDs. The support lookup only serves rows covering **all** configured districts;
  district-only rows are excluded. It only has an LK/countrywide lookup context.
- The stored report language must be `en`, `si`, or `ta` for legal lookup.
  Support cards prefer the stored language and fall back to English only when
  that resource supports English. Legal retrieval requires an exact language
  match; it does not translate. The demo below uses English.
- Source/reference data must still be within its verification window. New demo
  source records are dated 2026-11-28 and are due for re-verification by
  2035-12-31. Pre-existing rows are never overwritten by the add-only seed and
  retain their original verification dates.

### Migrations

Migrations are applied manually; the API does not apply them at startup. Check
the target database's migration ledger first. Several numeric prefixes collide,
so apply by **full filename**, not by sorting numbers.

For a fresh database, apply the relevant files in this dependency order:

1. Auth: `001_profiles.sql`, `002_nic_registry.sql`,
   `003_auth_service_role_permissions.sql`.
2. Reports and analysis: `004_reporting_tables.sql`,
   `005_reporting_functions.sql`, `006_incident_analysis.sql`,
   `007_case_reason_reviewer_disagreement.sql`.
3. Apply both distinct `008` files:
   `008_report_integrity_checks.sql` (the integrity worker is enabled by
   default) and `008_incident_analysis_tool_audit.sql` (the opt-in tool audit).
4. Apply `009_support_resources.sql`.
5. Apply both `010` files:
   `010_required_report_context.sql` and `010_legal_info_corpus.sql`.
6. Apply both `011` files:
   `011_analysis_referrals.sql` (stores resource/source IDs) and
   `011_report_history.sql` (the smoke test polls analysis state).
7. Apply `012_garbage_incident_type.sql`.

The similarly numbered emergency-contact, emergency-location-share, journey,
and hotspot migrations are not substitutes for these files. Follow
[migrations/README.md](app/db/migrations/README.md) and reconcile the actual
migration ledger before applying anything.

### Demo reference data

**Manual SQL Editor seed — never a migration:** paste the complete contents of
[`demo_data_insert.sql`](scripts/demo_data_insert.sql) into the Supabase SQL
Editor and run it as one batch. The file is plain UTF-8, wrapped in one
transaction, and contains only `INSERT ... ON CONFLICT DO NOTHING` statements
for `support_resources`, `legal_sources`, and `legal_source_chunks`. It has no
schema changes, and existing IDs are not updated or deleted. Do not apply it to
production. Do not load the older, non-idempotent generated support SQL or the
mixed `02_legal_sources.sql`.

The checked-in generator creates 33 synthetic legal source pairs: 11
lookup-eligible incident types in English, Sinhala, and Tamil. Garbage is
intentionally excluded by the app's lookup gate; `unknown` is covered only at
confidence >= 0.5. Passages are synthetic DEMO text, not law or legal advice.
The medical support row is explicitly not a real service. Existing support
rows are kept untouched. That means pre-existing support cards may not contain
a DEMO marker in their display name, and the API has no `demo` field for support
cards; keep the entire demo client visibly labelled DEMO.

The inventory observed during preparation was
`support_resources=3`, `legal_sources=4`, and `legal_source_chunks=4`. The 4
legal sources were active and current: three verbal-harassment languages and
one unsafe-environment Tamil source. The SQL includes all 4 existing IDs with
`ON CONFLICT DO NOTHING`; it also includes only DEMO-marked additions. For that
unchanged inventory, expected counts after running are
`support_resources=4`, `legal_sources=33`, `legal_source_chunks=33`.

To regenerate the source documents and SQL from the same checked-in sources:

```powershell
python scripts\gen_demo.py
python scripts\build_demo_data_insert.py
```

Existing source IDs in JSON are preserved; newly generated source IDs and all
chunk IDs use UUID5. Regenerating the SQL from unchanged sources is
byte-for-byte deterministic.

Before and after running the SQL, paste the SELECT-only contents of
[`demo_data_check.sql`](scripts/demo_data_check.sql) into the SQL Editor. It
reports total/current/DEMO-marked row counts and a per-incident-type,
per-language card/passages matrix. It excludes garbage and low-confidence
unknown by design. The optional
[`check_demo_coverage.py`](scripts/check_demo_coverage.py) is also read-only; it
uses the Supabase Data API and does not apply or modify data.

## Configure and start

Add the flag blocks above to `project/.env`, using the actual uppercase names.
Keep database/provider credentials and peppers in the ignored `.env`; never put
their values in this file. Restart the backend after changing flags:

```powershell
Set-Location -LiteralPath 'C:\path\to\She--UCSC\project'
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Use the base URL `http://127.0.0.1:8000`. Health is only a liveness check; it
does not verify migrations, data, provider access, or lookup readiness.

## Three-step smoke test

Use a test traveller's valid token in `$env:SAFE_STEP_TEST_TOKEN`. The report
text below is fictional DEMO text. `POST /reports/prepare` must run before
`POST /reports`; create consumes the preparation and schedules best-effort
background analysis.

### 1. Prepare and create one DEMO report

```powershell
$base = 'http://127.0.0.1:8000'
$token = $env:SAFE_STEP_TEST_TOKEN
if ([string]::IsNullOrWhiteSpace($token)) { throw 'Set SAFE_STEP_TEST_TOKEN to a test traveller token' }
$auth = @{ Authorization = "Bearer $token" }

$prepareBody = @{
  country = 'lk'
  region = 'western'
  draft_id = [guid]::NewGuid().ToString()
  operation_id = [guid]::NewGuid().ToString()
  source_revision = 1
  input_method = 'text'
  confirmed_text = 'DEMO: A passenger on a public bus was subjected to repeated unwanted shouted comments by a stranger and left at the next stop. No injury or weapon was reported.'
} | ConvertTo-Json -Depth 8
$prepared = Invoke-RestMethod -Method Post -Uri "$base/reports/prepare" `
  -Headers $auth -ContentType 'application/json' -Body $prepareBody

$createBody = @{
  country = 'lk'
  region = 'western'
  preparation_id = $prepared.preparation_id
  source_revision = 1
  subject = 'me'
  time = @{ period = 'afternoon' }
  consent_notice_version = 'v1'
  notice_locale = 'en'
  identity_sharing = 'anonymous'
} | ConvertTo-Json -Depth 8
$createHeaders = @{
  Authorization = "Bearer $token"
  'Idempotency-Key' = [guid]::NewGuid().ToString()
}
$receipt = Invoke-RestMethod -Method Post -Uri "$base/reports" `
  -Headers $createHeaders -ContentType 'application/json' -Body $createBody
$reportId = $receipt.report_id
Write-Output "DEMO report created: $reportId"
```

### 2. Wait for the analysis job

The job is best-effort, not a durable queue. Poll owner history until this
report's `analysis_state` is `completed` or `failed`; do not print the history
response because it includes report text.

```powershell
$analysisState = $null
for ($attempt = 0; $attempt -lt 36; $attempt++) {
  $history = Invoke-RestMethod -Method Post -Uri "$base/reports/history" `
    -Headers $auth -ContentType 'application/json' -Body '{"limit":50}'
  $item = $history.items | Where-Object { $_.report_id -eq $reportId } | Select-Object -First 1
  if ($item -and $item.analysis_state -in @('completed', 'failed')) {
    $analysisState = $item.analysis_state
    break
  }
  Start-Sleep -Seconds 5
}
if ($analysisState -ne 'completed') {
  throw "Analysis did not complete successfully; state=$analysisState (null means timeout/not found)"
}
Write-Output 'DEMO analysis completed'
```

### 3. Retrieve guidance

```powershell
$guidance = Invoke-RestMethod -Method Get -Uri "$base/reports/$reportId/guidance" -Headers $auth
$guidance | ConvertTo-Json -Depth 12
```

Expected response shape (IDs, contact values, and synthetic passage text depend
on the loaded DEMO rows; **none of these values is production advice**):

```json
{
  "status": "ready",
  "language": "en",
  "resources": [
    {
      "resource_id": "<DEMO UUID>",
      "category": "helpline",
      "display_name": "<DEMO name>",
      "display_language": "en",
      "contact_details": {
        "phones": ["<DEMO ONLY contact>"],
        "emails": [],
        "websites": [],
        "addresses": {}
      },
      "hours": "<DEMO hours>",
      "hours_language": "en",
      "source_url": "https://<DEMO source>"
    }
  ],
  "legal_passages": [
    {
      "source_id": "<DEMO UUID>",
      "chunk_id": "<DEMO UUID>",
      "title": "DEMO synthetic example, not law",
      "citation": "<DEMO citation>",
      "source_url": "https://example.com/demo-not-real",
      "language": "en",
      "version": "demo-1",
      "verified_at": "<DEMO timestamp>",
      "passage": "<synthetic DEMO text, not legal content>",
      "relevance_score": 0.75,
      "demo": true
    }
  ],
  "notice": {
    "si": "<fixed Sinhala general-information notice>",
    "ta": "<fixed Tamil general-information notice>",
    "en": "General information only; not legal advice."
  },
  "localized_notice": "General information only; not legal advice."
}
```

`ready` means at least one resource or legal passage was returned. If analysis
is pending, the endpoint returns `status: "pending"` with empty result lists.
If there are no eligible references/data—or a lookup fails—the service can
return `unavailable`; investigate the report's stored analysis state, feature
flags, exact language, source tags/expiry, resource district coverage, and DB
connectivity. A completed analysis does not guarantee both lists are nonempty.

## Smoke result for this workspace

**Unverified.** I did not create a report. A test traveller bearer token was not
supplied, and the configured database was not independently confirmed to be a
disposable development target. Creating a report would persist data and schedule
an external-model job, so I did not write to an unverified target. The two data
import commands were validated without connecting to a database; the actual API
smoke requires the prerequisites above.
