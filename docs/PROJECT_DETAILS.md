# SafeStep: project details

**A multi-agent system that turns anonymous incident reports into checked, privacy-protected evidence, and uses it to support safer journey decisions.**

| | |
|---|---|
| Team | She#, University of Colombo School of Computing |
| Members | Nadhiya Nashath, Ravindi Fernando, Sathya Abeytunge, Anuki Wanniarachchi |
| Domain | Public safety in urban mobility |
| Repository | NadhiyaNashath/She--UCSC |
| Setup | [README](../README.md) |
| Workflows and diagrams | [Workflow.md](Workflow.md) |

## 1. Problem

Harassment on streets and public transport forces women and girls to change their routines, travel times and destinations. It is under-reported, and existing information does not help one person decide how to travel today.

- Women's safety when travelling independently and navigating public spaces remains a significant global concern as well. Research indicates that women experience disproportionate safety concerns when walking alone, particularly after dark.

- According to Gallup's Global Safety Report 2025, based on surveys conducted across 144 countries and territories in 2024, 32% of women reported feeling unsafe walking alone at night in their local area. Similarly, a 2021 UN Women study involving 16,154 women across 13 countries found that 54% felt unsafe walking alone at night. These findings demonstrate that concerns about personal safety are not confined to particular countries or environments but represent a widespread barrier to women's independent mobility.

- Research also highlights the prevalence of harassment in public spaces, particularly among younger women. The UK's Office for National Statistics reported that 27% of women had experienced harassment in the previous year. A separate UN Women UK study found that 71% of women surveyed had experienced sexual harassment in public spaces, increasing to 86% among women aged 18–24. These experiences include unwanted sexual comments, intimidation, following and other forms of unwanted attention, illustrating that threats to women's safety are not limited to physical assault.

- The consequences extend beyond individual incidents. Safety concerns can influence how women organise their everyday lives, including avoiding certain locations, changing travel times, choosing longer routes, seeking accompaniment and limiting participation in activities outside their homes. These restrictions can create additional time and financial burdens while reducing access to educational, professional and social opportunities. For example, a World Bank study by Borker (2021), examining the educational choices of female university students in Delhi, estimated that women were willing to accept approximately 27 additional minutes of daily travel to use a route perceived as safer. This illustrates how safety considerations can influence important life decisions and create indirect barriers to education and opportunity.

- In Sri Lanka, the available research similarly identifies significant concerns regarding women's safety and freedom of movement. A nationwide UNFPA study involving 2,500 women and girls aged 15–35 across all nine provinces found that 90.12% had experienced sexual harassment in public places. The study also reported that harassment affected respondents' personal lives (44.44%), educational productivity (28.76%) and work performance (37.12%). Only 4.32% indicated that they had sought police assistance.

- A 2022 study by Karunarathne and Amarasingha, involving 450 women in Sri Lanka's Western Province, found that 42% strongly indicated experiencing harassment-related problems after dark. A 2025 study examining women's emotional safety in Pettah, Colombo, also identified limited visibility, obstructed sightlines and congestion as factors contributing to discomfort and avoidance of certain public spaces. 

The global and Sri Lankan evidence establishes the importance of addressing both actual safety concerns and perceived insecurity, particularly for women travelling independently and navigating unfamiliar or potentially vulnerable environments.

**Users:** women and girls travelling on foot or by car; reporters, who need privacy; and authorities, who need area-level evidence.

## 2. Solution

1. **Location-Based Safety Intelligence**
   - Identify potential hotspots using aggregated incident reports and geographical clustering.

2. **AI-Powered Route Risk Assessment**
   - Compare alternative routes based on reported incident exposure, journey context and travel time.

3. **AI-Powered Incident Reporting**
   - Report harassment and safety incidents through text or voice, with multilingual support.

4. **Community-Driven Safety Awareness**
   - Transform individual experiences into collective, location-specific safety insights.

5. **Personalised Safety Guidance**
   - Provide relevant support resources, legal information and recommendations based on incident analysis.

6. **SOS & Emergency Location Sharing**
   - Access emergency contacts, initiate SOS requests and share live location through expiring tracking links.

7. **Authority Dashboard & Incident Escalation**
   - Enable authorised officers to monitor safety hotspots, identify emerging patterns and make informed decisions to improve public safety.
   - Escalate high-severity incidents to relevant authorities with the user's consent.

From reporting incidents to understanding risks and making more informed travel decisions.

### 3. Multi-agent design

SafeStep uses three agents. The report job runs the Incident Analysis Agent and the Integrity agent and the journey worker runs the Route Risk Agent and Integrity Agent, which share an AgentMessage contract. 

### Agents and responsibilities

| Agent | Role |
|---|---|
| Incident Analysis Agent | Identifies the type of incident, extracts key information, detects potential red flags and evaluates observable risk factors to classify severity. Provides post-incident support and guidance, including relevant support resources and legal information |
| Route Risk Agent | Evaluates alternative routes using hotspot exposure and journey context to recommend a route with comparatively lower reported exposure |
| Integrity Agent | Checks reports for duplicates, patterns, anomalies, identifying information and missing details, and audits route advice for unsupported recommendations |

### Orchestration and task delegation

SafeStep does not let agents decide among themselves who works next. Code decides it.

**Orchestrator.** The orchestrator reads specific fields on the case record and routes the record to the next stage. Agents do not call each other directly. Each agent writes its result to its own section of the shared case record, and the next agent reads from that record.

**Delegation by workflow**

| Workflow | Who does what | How work is delegated |
|---|---|---|
| Incident reports | Incident Analysis Agent: classifier, Severity Assessor, Severity Critic, Severity Reviser and an optional tool step | A background job runs the stages in sequence and passes typed results from one stage to the next |
| Journeys | Route Risk Agent and Integrity Agent | A LangGraph state graph holds a validated case record. The Route Risk Agent drafts advice from aggregate route facts, while the Integrity Agent assesses the evidence in parallel, then audits the draft |
| Report queue | Integrity Agent | A background job processes new reports, checking for duplicates and patterns against a scoped, redacted report and bounded history |

**Delegation of checking.** The agent that writes advice or a severity judgement is never the one that checks it. The Integrity Agent audits route wording and evidence, and can also check reports for duplicates, patterns and anomalies.

**Feedback loops.** Work can be sent back in two places:

1. Inside incident analysis, the Severity Critic can challenge the Severity Assessor's judgement, and the Severity Reviser may revise it once.
2. The Integrity Agent can send route drafts back to the Route Risk Agent.

The Integrity Agent's report checks do not send reports back to the Incident Analysis Agent. They run as a separate rules-based job, and their flags decide whether a report is left off the map.

**Human oversight.** Authority officers review serious cases and any report whose analysis failed. They confirm, dismiss or request more information. They see the user identity only with consent.

### Communication and shared state

Agents do not talk to each other freely. They communicate through one shared record, and every handoff is structured, visible and capped.

**Case record.** Each report or journey has one case record: a schema-validated JSON object stored in the database. An agent reads only the fields it needs and writes a structured message to its own section. It cannot overwrite another agent's section.

**Two-way exchanges.** Only two exchanges are genuinely two-way: the Severity Critic challenging the Severity Assessor, and the Integrity Agent sending route drafts back to the Route Risk Agent. Each is limited to one round.

**What shared state gives us**

- **Visible handoffs.** Every message is stored and traceable, so no agent decision is hidden.
- **Capped loops.** One revision per exchange means a report or journey cannot stall.
- **Least privilege.** An agent cannot gain tools by asking another agent, because tool access is set in code and not passed through messages.
- **Replayability.** A recorded case can be replayed through any single agent for testing.
- **Privacy.** Agents work from redacted text and aggregate facts, and user identity is revealed to officers only with consent.

### Why more than one agent

- **Independent checking.** The one who writes advice or a severity judgement is not the one who checks it. A single prompt that writes advice and also judges its own safety tends to overlook its own errors. A separate assessor, critic and integrity agent can challenge the analyst.
- **Parallel work to increase performance.** Incident analysis and integrity checks are separate concerns on the same input and run at the same time. Low-confidence severity assessments can also be sampled in parallel.
- **Testable and replaceable parts.** Each part can be tested and replaced on its own. Analysis accuracy, integrity-check quality and advice faithfulness can be measured separately.
- **Least privilege.** Each agent has only the information and tools its task needs.

**Looking ahead.** We retain the multi-agent design as a foundation for future global expansion and scalability, where task decomposition, parallel processing and role specialization are more likely to offer benefits.

### Changes from the proposal

| Proposal said | What we built | Why | Where |
| --- | --- | --- | --- |
| Nominatim and OpenStreetMap data for places | **Photon** for place search and for naming hotspot areas. It uses the same OpenStreetMap data. **Geoapify** is the backup, used only when Photon cannot be reached and `GEOAPIFY_API_KEY` is set. Routing still uses OSRM on OpenStreetMap data, as proposed. | The public Nominatim service does not permit search-as-you-type, which the journey planner needs. Requests go through the backend, so the phone never calls the provider directly and queries are never logged. | [places.py](../project/app/modules/journeys/places.py), [area_names.py](../project/app/modules/hotspots/area_names.py), [journeys and hotspots](../project/docs/journeys-and-hotspots.md#L125) |
| Voice reports in Singlish | Voice reports are recorded in Sinhala, Tamil or English, chosen before recording. A Singlish speaker picks English or Sinhala; typed Singlish is detected automatically. | Whisper accepts only one language code per recording, and has none for Singlish. | [VoiceInputModal.tsx](../frontend/src/features/reporting/components/VoiceInputModal.tsx), [useVoiceCapture.ts](../frontend/src/features/reporting/hooks/useVoiceCapture.ts) |
| Follow-up questions when details are missing | The time and street lighting are asked for before submitting. **AI follow-up questions after submission are still a placeholder.** | Not finished yet. | [reportContext.ts](../frontend/src/features/reporting/reportContext.ts), [reports service](../project/app/modules/reports/service.py) |
| Semantic duplicate detection across languages | Duplicates are flagged when the report text matches after normalisation. Reports in different languages are not matched. | Not finished yet. | [duplicates.py](../project/app/agents/integrity/duplicates.py) |
| Each report or journey stored as a case record, with agent handoffs appended to a trace log | **Journeys only.** A journey is stored as a validated case record with its trace. A report is stored as database rows for the report, its analysis and its integrity result, not as a single case record. The analysis row's severity trace records only that the critic or reviser was unavailable; the severity stages themselves are written to the server log. | The unused report graph was removed, and report analysis runs as ordinary background jobs. | [013_route_advice_case_record.sql](../project/app/db/migrations/013_route_advice_case_record.sql), [015_incident_analysis_severity_trace.sql](../project/app/db/migrations/015_incident_analysis_severity_trace.sql), [job.py](../project/app/agents/incident_analysis/job.py) |
| Two-way handoffs between the Integrity and Incident Analysis agents, capped at one round | **Not built.** Report analysis and the integrity checks run as separate background jobs. The one-round exchanges that exist are critic to severity reviser, and Integrity to Route Risk. The unused report graph was removed. | Our own evaluation found little gain from more agents on reports. | [job.py](../project/app/agents/incident_analysis/job.py), [graphs.py](../project/app/agents/orchestrator/graphs.py), [diagnosis](multi-agent-diagnosis.md) |
| For sparse areas, show "not enough data" | The words "not enough data" are not shown. A route with nothing reported on it is labelled **No reports on it**, the map notes say a blank space does not mean a place is safe, and advice states how many reports it rests on when there are some. | The shorter label states exactly what is known. A route is still never called safe. | [journeys and hotspots](../project/docs/journeys-and-hotspots.md), [rules.py](../project/app/agents/orchestrator/rules.py) |
| Reviewers see no reporter identity | Officers see a reporter's contact details only while that reporter consents to sharing them, and only in the officer's own regions. | Consent lets an officer follow up a serious case. | [authority API](../project/docs/authority-api.md) |
| Trusted contacts stored on the traveller's device | Contacts are stored in the traveller's account in Supabase, protected by row-level security. | They follow the account to a new phone. | [006_emergency_contacts.sql](../project/app/db/migrations/006_emergency_contacts.sql) |
| One tap to call a contact or emergency services; SOS support | One tap calls a saved contact or prepares an SMS with a location link. **SOS alert dispatch, nearby police lookup and a one-tap emergency services call in the SOS screen are not built.** | Not finished yet. | [emergency feature](../frontend/src/features/emergency), [SOS router](../project/app/modules/sos/router.py) |

#### Added beyond the proposal

| What | Notes | Where |
| --- | --- | --- |
| Legal information matched to the incident category | Off by default (`REPORT_TOOL_LEGAL_INFO_ENABLED`) | [legal_info](../project/app/modules/legal_info) |
| Support resources in the traveller's language | Off by default (`REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`) | [support_resources](../project/app/modules/support_resources) |
| Location sharing from SOS, with a tracking page that expires after 30 minutes | Separate from journey sharing | [SOS service](../project/app/modules/sos/service.py) |
| Journey sharing with a tracking page for an emergency contact | Only a hash of the link is stored, and only the latest position | [journeys and hotspots](../project/docs/journeys-and-hotspots.md) |

Claim-by-claim pointers are in [CLAIMS.md](CLAIMS.md). The same tables are in the [README](../README.md#changes-from-the-proposal).

## 4. Technology stack and trade-offs

Rationales and trade-offs below are inferred from the integration and documented design where indicated.

| Component | Choice | Why it fits | Alternatives and trade-off |
|---|---|---|---|
| Application and orchestration | Python, FastAPI, Pydantic. LangGraph for route advice, async Python for live incident analysis | Typed REST contracts and APIs, strong AI libraries, explicit branch and revision limits, validated messages | The repo contains both graph and async-worker patterns. The graph exposes joins and transitions, while the worker injects adapters and calls storage explicitly. One service to scale |
| Language model and speech | Groq chat with openai/gpt-oss-20b by default, and Whisper whisper-large-v3 for transcription | Open-weight, fast, with tool calling. A shared text model sits behind role-specific adapters. Separate transcription lets the user confirm the text before it is prepared | We considered Google Cloud, but it was too expensive for this project. Deterministic route templates are the shipped alternative to model drafting. Report chat fallback can use another configured Groq model. One provider concentrates quota and availability risk, free-tier rate limits apply. |
| Storage and retrieval | Supabase Auth and Postgres with RPC and row-level security. Structured support filters and legal metadata and tag retrieval with GIN indexes. scikit-learn DBSCAN groups coarse incident points | Authentication, scoped and verifiable records, deterministic retrieval, and clustering that finds dense groups without a preset count | The design considers local multilingual embeddings for a larger reviewed corpus. The current implementation uses lexical and metadata coverage and has no vector database, embedding model or reranker. DBSCAN needs at least 3 reports. Migrations are applied by hand |
| Routing and places | OSRM for routes, Photon for place search and hotspot area names, Geoapify as backup when Photon fails and a key exists. **Change from the proposal:** the proposal named Nominatim for places; we use Photon, on the same OpenStreetMap data ([places.py](../project/app/modules/journeys/places.py)) | Open data for walking and driving. Street-network alternatives feed deterministic exposure scoring. Photon allows search-as-you-type, which the public Nominatim service does not permit. Searches go through the backend and are never logged. Backup search is explicit | The repo includes an optional self-hosted OSRM. Managed endpoints reduce local setup but introduce service dependence and public service limits. No live traffic |
| Clients | Expo and React Native for mobile. React, Vite and Leaflet for the authority console. Zod contracts | One code base for Android and iOS, native reporting and travel flows, a light browser-based console for officers, and client-side schema validation | API data and labelled mock content support different demo needs. Native maps require a development build per the mobile setup guide. No background location on mobile |

Deterministic work (redaction patterns, location coarsening, clustering, route scoring, escalation) is plain code, so it is testable and costs no model calls.

## 5. Engineering depth and adaptability

### 5.1 Working planning, routing and adaptive workflows

**Report workflow.** The path a report takes depends on what the report contains.

1. **Language.** Script-first language classification decides whether translation is needed, and translation is conditional.
2. **Context.** The assessment can supply the incident time and lighting. If the time is missing or the lighting qualifies, the user is asked through structured prompts, and SQL requirements enforce that the context is present.
3. **Review.** The Severity Critic can request one revision of the severity assessment.
4. **Escalation.** A final high severity, or a serious red flag, triggers escalation.
5. **Guidance.** After severity review, a fixed lookup mapping chooses the allowable support and legal categories.

**Journey workflow.** The amount of model work depends on the evidence available.

1. **Constrain the route set.** OSRM alternatives, reported hotspot exposure, and the traveller's mode and extra-time selection limit which routes are eligible.
2. **Skip unnecessary investigation.** Single-route or zero-exposure paths avoid model investigation.
3. **Investigate only when it matters.** Multiple eligible routes with evidence can trigger bounded tool calls when the route model is enabled.
4. **Handle changed preferences.** A revised trip preference is evaluated in a new request.

### 5.2 Output validation and feedback mechanisms

- **Report preparation.** Prepare uses regex redaction, model-assisted name and address redaction, a local recheck, and placeholder preservation for translation. Prepare and SQL validate source revision, scope, incident time, lighting and idempotency before publication. 
- **Incident analysis.** Model outputs and evidence factors are validated. The critic can trigger one bounded severity revision and re-review. Tool arguments, results and policy are checked before use. 
- **Route advice.** Draft checks reject unsupported assurances and unfaithful wording. The Integrity Agent can request one revision, and if the draft still fails, the graph switches to a deterministic template.

### 5.3 Handling of complex tasks and changing requirements

- **Varied inputs.** Reports can arrive in different languages and with missing details. Language is classified first and translation happens only when needed. Missing time or lighting goes back to the user through structured prompts instead of being guessed.
- **Competing signals.** A final high severity or a serious red flag triggers escalation, and a fixed mapping keeps the support and legal categories within what policy allows.
- **Changing traveller needs.** A changed mode, time budget or trip preference is evaluated as a new request against the same route and exposure data, so earlier advice is never patched.
- **Varying evidence.** The route workflow scales its effort to the evidence. Single-route and zero-exposure cases skip model investigation, while multiple eligible routes with evidence get bounded tool calls.

## 6. Reliability, security, observability and scale

### 6.1 Reliability

Model calls have deadlines, bounded retries and a rate limiter. Outputs are validated against schemas. Every agent path has a fallback: a human-review case for failed analysis, and rule-written text for failed advice.

| Failure | Detection | Recovery |
|---|---|---|
| Duplicate or stale preparation or create | Operation IDs, revisions, leases and idempotency keys checked by RPCs | Return the completed result for a valid replay. Reject stale, conflicting or expired operations with a safe code.|
| Report chat is rate limited | Provider status and reason, and a local admission deadline | Supported analysis adapters use bounded backoff and provider retry hints where available, and can use a configured same-provider fallback. |
| Critic or reviser unavailable or invalid | Provider error, or a reply that fails schema validation | Keep or restore the initial assessment and record `critic_unavailable` in the severity trace. The analysis completes. Only a failed classifier or Severity Assessor follows the job failure path. |
| Core analysis fails or times out | Job error, deadline or stale pending lease | Write a failed result and a human-review case where the claim is valid. A periodic sweep can re-run eligible stale pending work. Withdrawn or superseded work stops quietly. |
| Optional lookup fails, or route wording is rejected | Tool policy, schema or deadline check, or Integrity audit | Use bounded, policy-approved retrieval where available. The route graph allows one revision and then a validated deterministic template. |
| Place search upstream fails | Photon transport or upstream failure | Try Geoapify when configured, and temporarily skip the failed Photon service. |

### 6.2 Privacy and security

- **Redaction.** Names, addresses, phone numbers and ID numbers are redacted before storage. The regex pass runs before model-assisted name and address removal, so the redactor can still see those strings, and redaction can miss details.
- **Location.** Stored coordinates are coarsened to about 1 km, and at least 3 reports are needed for an area.
- **Identity separation.** Reporter ownership and identity are kept apart from reports, behind row-level security. Owner-HMAC and consent-backed identity are separate, private report state.
- **Officer and human reviewer access.** Officers work from redacted report content. They see the reporter's identity only when the reporter has given consent.
- **National ID numbers.** They are never stored, only a keyed hash used to prevent duplicate accounts.
- **Share links.** They are stored only as hashes, and only the latest position is kept.
- **Access control.** The backend validates Supabase JWTs and traveller and officer roles. Analysis RPCs use the service role, authority operations are scope-checked, and allowlisted agent tools receive scoped facts only.
- **Voice.** Raw voice is handled in memory in the backend transcription adapter.
- **Secrets.** Secrets are loaded from backend settings. Names appear in the example env file, and real env files are git-ignored.

### 6.3 Observability

- **Request logs.** `JsonFormatter` and `RequestIdMiddleware` emit JSON request metadata.
- **Analysis logs.** They record fixed stage and reason codes, factor values and timing, without report text.
- **Route traces.** The route orchestrator records dispatch and results, including validated route output, in its case trace. A recorded journey can be replayed through one agent.
- **Evaluation.** The evaluation records calls, tokens and time. The following trace rows are abridged from the actual evaluator run for `low_verbal_01`.

```json
{
  "id": "low_verbal_01",
  "reviews": [{"reason_code": "agree"}],
  "call_metrics": {
    "calls": [
      {"operation": "INCIDENT_ANALYSIS", "attempt": 1, "status_code": 200},
      {"operation": "SEVERITY_ASSESSMENT", "attempt": 1, "status_code": 200},
      {"operation": "SEVERITY_CRITIC", "attempt": 1, "status_code": 200}
    ]
  }
}
```

[JsonFormatter](https://github.com/NadhiyaNashath/copy/blob/main/project/app/core/logging.py) · [run_agent](https://github.com/NadhiyaNashath/copy/blob/main/project/app/agents/orchestrator/trace.py) · [Full pipeline trace](https://github.com/NadhiyaNashath/copy/blob/main/project/docs/evidence/analysis_eval_full_pipeline.json)

### 5.3 Handling of complex tasks and changing requirements

**Complex tasks.** Complex tasks are split into narrow stages with a limit on each one.

- **Incident analysis is decomposed.** A hard judgement such as severity is split into classification, evidence-factor assessment, critique and one revision. The classifier's type and red flags are preserved while severity is reviewed.
- **Competing signals are resolved by rules.** A final high severity or a serious red flag triggers escalation. A fixed lookup mapping then limits the support and legal categories to those policy allows.
- **Journey advice is decomposed.** OSRM supplies the alternatives, deterministic code scores exposure, the Route Risk Agent drafts the advice and the Integrity Agent audits it.
- **Effort scales with the evidence.** Single-route and zero-exposure journeys skip model investigation. Multiple eligible routes with evidence get bounded tool calls. Low-confidence severity assessments can be sampled in parallel.
- **Every loop is capped.** Each feedback loop allows one revision, then a deterministic fallback or a human-review case takes over.

**Changing inputs.** The workflow adapts when the input or the user's needs change.

| Change | How the design adapts |
|---|---|
| Report in another language | Script-first language classification runs first. Translation is conditional, and placeholders are preserved. |
| Missing incident time or lighting | The user is asked through structured prompts and SQL requirements enforce the context. The system does not guess. |
| Traveller changes mode, time budget or trip preference | The change is evaluated as a new request against the same route and exposure data. Earlier advice is never patched. |
| Report edited or withdrawn during processing | Source revisions, leases and idempotency keys reject stale or conflicting work. Withdrawn or superseded work stops quietly. |
| Optional lookup or provider fails | Bounded, policy-approved retrieval or a deterministic template takes over. A critic or reviser failure, whether the provider is unreachable or the reply is invalid, keeps the initial assessment. |
| Too few reports in an area | Hotspots need at least 3 reports, so thin data is not presented as a pattern. |

**Changing requirements.** The design is built so that requirements can change without a rewrite.

- **Replaceable parts.** Modules communicate through shared schemas, so agents, models and tools can be swapped without changing the rest. A role-specific adapter sits between each agent and the shared text model.
- **Configuration over code.** Country behaviour is configuration, and optional tools and route-model drafting are gated by flags.
- **Testable changes.** A recorded case can be replayed through any single agent, so a change to a prompt, model or rule can be checked against known cases.
- **Growth path.** More traffic needs a paid model tier, a job queue and a hosted router. The design also considers local multilingual embeddings for a larger reviewed legal corpus. We retain the multi-agent design for future expansion, where task decomposition and role specialisation are more likely to help.

## 7. Scalability and future readiness

SafeStep is built to grow in three directions: more agents, models and tools; more traffic; and more countries. The sections below set out what is implemented today, what the current limits are, and what the expansion path looks like. We have considered global scalability in the design, and we state plainly which parts are ready now and which remain future work.

### 7.1 Modular architecture

Modules talk through shared schemas, so agents, models and tools can be added or replaced without changing the rest of the system.

- **Tools.** Tools are added with `AnalysisToolDefinition` and `AnalysisToolRegistry.register`. Each tool has typed inputs and results, a scoped policy and a feature flag, so a new tool cannot gain access beyond what its policy allows.
- **Models.** A role-specific adapter sits between each agent and the shared text model, so the model or provider can be swapped without changing agent logic. Route drafting and report analysis can use different configured models.
- **Testing a change.** A recorded case can be replayed through any single agent, so a change to a prompt, model or rule can be checked against known cases first.

### 7.2 Concurrency, latency and cost

**Concurrency and latency**

- **Responses do not wait for analysis.** API responses can precede background analysis.
- **Non-blocking workers.** The worker uses `asyncio.to_thread` for synchronous database work, and `asyncio.gather` for low-confidence severity samples and eligible deterministic lookups.
- **Bounded queue work.** The Integrity poller processes at most ten queue claims per batch.
- **Reuse.** The route worker caches approved model advice for matching facts, and revalidates the cached route pick before reuse.

**Inference budget and cost**

- **Rate limiting.** The in-process Groq token bucket defaults to six requests per minute with a burst capacity of one.
- **Fewer model calls.** Prompt and completion budgets, bounded rounds and deterministic short paths reduce avoidable calls. Single-route and zero-exposure journeys skip model investigation, and redaction, coarsening, clustering, route scoring and escalation are plain code with no model cost.
- **Measured usage.** The recorded comparison persisted token counts, so cost can be calculated from real usage.

**Operating cost**

At Groq's list prices, an average report costs about **$0.001**, a journey with model route advice about **$0.0005**, and 1,000 users cost about **$1 a month with the default settings** or **$22 a month with route advice and its audit switched on**. Journeys, not reports, drive the cost: a user makes far more of them.

| Item | Tokens or units | Cost (USD) | Basis |
|---|---|---:|---|
| Incident analysis, per report | 3614 in / 631 out, 3.5 calls | $0.00046 | **Measured**: `full_pipeline` run 2026-11-29, 1 run, 36 cases, retries and failures included |
| Preparation: name redaction + context extraction | ~675 in / ~400 out, 2 calls | $0.00017 | **Estimated** from prompt length; not measured |
| Preparation: language detection + translation | ~430 in / ~400 out, 2 calls | $0.00015 | **Estimated**; Sinhala and Tamil reports only |
| Voice transcription | 60 s of audio | $0.00185 | Groq Whisper Large V3 list price; 10 s minimum per request |
| **English text report** | | **$0.00063** | analysis + preparation |
| **Sinhala or Tamil text report** | | **$0.00078** | + translation |
| **Average report** | | **$0.00103** | 20% non-English, 20% voice |
| Journey, single-agent route advice | 2746 tokens, 1 call | $0.00030 | **Measured**: 1 route scenario, committed 2026-12-03; tokens not split in/out, 15% output assumed |
| **Journey, route advice + audit (multi-agent)** | 4830 tokens, 2 calls | **$0.00053** | **Measured**: same single scenario |
| Journey, upper range | 8,000 tokens | $0.00087 | Top of the 5-8K per scenario seen in route runs |

**Per 1,000 users a month**

| Configuration | Reports | Journeys | Total (USD) |
|---|---:|---:|---:|
| Defaults (route advice off) | $1.03 | $0.00 | **$1.03** |
| Route advice on, single agent | $1.03 | $11.95 | **$12.98** |
| Route advice + audit on | $1.03 | $21.01 | **$22.04** |
| Route advice + audit, 8K-token journeys | $1.03 | $34.80 | **$35.83** |

Assumptions: `reports_per_user_month` = 1, `journeys_per_user_month` = 40, `share_non_english` = 0.2, `share_voice` = 0.2, `voice_seconds` = 60, `prep_output_tokens_per_call` = 200, `route_output_share` = 0.15, `share_journeys_with_model_advice` = 1.0. Prices: $0.075 / $0.3 per 1M input/output tokens for `openai/gpt-oss-20b`, $0.111 per audio hour for Whisper Large V3 (checked 2026-12-04).

What these figures do and do not include:

- **Measured versus estimated.** The analysis tokens come from one recorded run of 36 short fictional reports, from before the 2026-12-01 to 2026-12-04 fixes; the current pipeline makes a similar number of calls but has not been re-measured. Journey tokens come from a **single** route scenario. Preparation calls (name redaction, context extraction, language detection, translation) were never measured and are estimated from prompt length.
- **Report length.** The eval reports average 73 characters. A real report of about 1,000 characters adds roughly 250 input tokens to each of the 4-6 calls that read it, about $0.0001 per report, which does not change the totals materially.
- **Usage assumptions** (1 report and 40 journeys per user a month, 20% Sinhala or Tamil, 20% voice) are placeholders, not measured behaviour. Every journey is assumed to need model advice, an upper bound: single-route and zero-exposure journeys skip the model, and approved advice is reused.
- **Not included:** hosting, Supabase, map routing, the opt-in report tool analyst (off by default, not measured), and any human review time.
- **Prices** are list prices for `openai/gpt-oss-20b` from third-party price trackers (latest checked 2026-11-19; Groq's own page was not read directly) and Groq's own page for Whisper Large V3. The free tier (200K tokens a day) covers roughly 35-40 reports a day (about 5,300 tokens each) and none of the journey load above, so these volumes need a paid key.
- Re-run `python scripts/operating_cost.py` from `project/` after changing a price or assumption.

**Current limits**

- Background jobs are not a durable queue.
- Route advice reuse is per process.
- The rate limiter is in-process, so it does not coordinate across several instances.
- The model's free tier allows about a comparison or two of AI advice per minute.

More traffic needs a paid model tier, an externally managed job queue, a distributed inference limiter and a hosted router.

### 7.3 Interoperability and expansion path

**Implemented today**

- **External contracts.** REST and OpenAPI, with shared typed schemas, are the implemented external contracts. Tool calls use internal adapters.
- **Extension points.** Country and localisation configuration, and OSRM region settings, let the system be set up for a new place without code changes.

**Expansion path**

1. **New  countries.** Add a country configuration and an OSRM region, and review the support and legal resources for that country.
2. **Global scale.** We have considered global scalability. Country behaviour is configuration, routing can be hosted per region, and hotspot clustering and the minimum of 3 reports per area work the same way anywhere. At global scale, task decomposition, parallel processing and role specialisation are also more likely to pay off, which is why we retain the multi-agent design.
3. **Local languages.** The design considers local multilingual embeddings for a larger reviewed legal corpus.
4. **Future interoperability.** MCP, a distributed inference limiter, an externally managed incident-analysis queue and measured model tiering remain possible future work.


## 8. Technical validation and reproducibility

### 8.1 Single-agent versus multi-agent comparison

`run_eval.py` processes the same checked-in 36 fictional. Baseline escalation uses the same deterministic policy for all variants. The full variant runs the classifier plus severity assessment and review, using an in-memory repository, with optional tool lookup disabled.

Samples: [input and output samples](../project/samples/README.md)

**How to read the table.** Accuracy is over all 36 cases, with an unfinished case counting as wrong. The figure in brackets is over completed cases only. Escalation recall and under-rated severity are over completed cases.

| Who | Completed | Type | Severity | Escalation | Under-rated severity | Escalation recall | Median seconds per case | Model calls | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| classifier_only | 36/36 | 94.4% (94.4%) | 86.1% (86.1%) | 94.4% (94.4%) | 4 | 100.0% | 0.6 | 36 | 25,508 |
| classifier_assessor | 33/36 | 86.1% (93.9%) | 83.3% (90.9%) | 86.1% (93.9%) | 1 | 100.0% | not recorded | 78 | 102,633 |
| full_pipeline | 32/36 | 80.6% (90.6%) | 80.6% (90.6%) | 86.1% (96.9%) | 2 | 100.0% | 2.0 | 127 | 152,823 |

**Test conditions**

- **classifier_only:** run 2026-11-29 13:20 UTC, model `openai/gpt-oss-20b`, 1 retry per failed case.
- **classifier_assessor:** run 2026-11-28 18:22 UTC, model `openai/gpt-oss-20b`, 1 retry per failed case.
- **full_pipeline:** run 2026-11-29 13:10 UTC, model `openai/gpt-oss-20b`, 1 retry per failed case. 8 finished cases were carried over from an earlier run without timing.

**Observation on multi-agent vs. single-agent performance.** The evaluation highlights the importance of balancing architectural complexity with task requirements. While a single-agent approach demonstrated efficiency within the current country-specific scope, the multi-agent architecture introduces a modular and scalable foundation. Its potential advantages in parallel execution, task specialization, and coordination are expected to become more significant as the system evolves to support broader geographical coverage and more complex operations.

### 8.2 Human assessment

Three raters labelled the same 36 fictional cases, blind to the expected answers. Their results use the same measures as the table above, so people and agents can be compared directly.

| Who | Completed | Type | Severity | Escalation | Under-rated severity | Escalation recall | Median seconds per case |
|---|---|---|---|---|---|---|---|
| rater_1 | 36/36 | 91.7% | 88.9% | 94.4% | 0 | 87.5% | 40.0 |
| rater_2 | 36/36 | 94.4% | 91.7% | 97.2% | 2 | 100.0% | 40.5 |
| rater_3 | 36/36 | 88.9% | 86.1% | 91.7% | 2 | 87.5% | 40.0 |

## 9. Disclosure of AI tools and models

### 9.1 Development assistance

The development tools below are supplied by the team for disclosure. The repository alone does not map model sessions to individual changes. Codex used repository evidence to prepare this document and the companion workflow for team review.

| Tool or model | Purpose | Project contribution | Human review performed |
|---|---|---|---|
| Anthropic Claude Pro subscription | Chat-based development assistance | Specific components and conversations to be confirmed | Review scope to be confirmed |
| Claude Code | Code generation, repository analysis, refactoring, debugging and documentation | File and feature attribution to be confirmed | Review and tests to be confirmed |
| Claude Opus | Model used during development | Exact tasks and affected components to be confirmed | Team confirmation pending |
| Claude Sonnet | Model used during development | Exact tasks and affected components to be confirmed | Team confirmation pending |
| OpenAI Codex | Repository evidence review and evaluator documentation | This document and the companion workflow | Team review pending at drafting |

### 9.2 Runtime models and APIs

| Provider and API | Model or configuration | Runtime use |
|---|---|---|
| Groq OpenAI-compatible audio transcription | `whisper-large-v3` | Backend text transcription with segment review hints |
| Groq OpenAI-compatible chat completions | `GROQ_TRANSLATION_MODEL`, which defaults to `openai/gpt-oss-20b` | Language classification when heuristic evidence is insufficient, name and address redaction after the regex pass, faithful English translation, context extraction, incident classifier, Severity Assessor, Critic, Reviser and optional tool analyst |
| Groq chat fallback | `GROQ_FALLBACK_MODEL`, which has no default ID | Supported incident classifier, assessor, critic and reviser adapters can switch model within the same provider after qualifying failures. The committed full-pipeline run has a null fallback |
| Groq route chat backend | `ROUTE_ADVICE_MODEL`, which defaults to `openai/gpt-oss-20b` | Opt-in Route Risk drafting, and an independently opt-in Integrity route fidelity audit |

