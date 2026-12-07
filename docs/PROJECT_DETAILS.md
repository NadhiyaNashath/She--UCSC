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
| Incident reports | Incident Analysis Agent (classifier, Severity Assessor, an independent verifier and an optional tool step; a Severity Critic and Reviser exist but are off by default), then the Integrity Agent | A LangGraph report graph holds a validated case record. Incident Analysis runs first: the classifier, then the assessor and verifier together, passing typed results from stage to stage. Integrity then checks the finished analysis and can send it back once. Decision rules choose whether an officer sees it |
| Journeys | Route Risk Agent and Integrity Agent | A LangGraph state graph holds a validated case record. The Route Risk Agent drafts advice from aggregate route facts, while the Integrity Agent assesses the evidence in parallel, then audits the draft |
| Report queue (backup) | Integrity Agent | A background job checks any report the graph missed for duplicates and patterns, against a scoped, redacted report and bounded history |

**Delegation of checking.** The agent that writes advice or a severity judgement is never the one that checks it. The Integrity Agent audits route wording and evidence, and can also check reports for duplicates, patterns and anomalies.

**Feedback loops.** Work can be sent back in three places:

1. Inside incident analysis, the verifier checks the classifier and Severity Assessor independently. When they disagree, the higher severity is kept and the report goes to an officer instead of a model revising it. (The older Severity Critic and Reviser loop, which could revise the assessment once, is off by default: in our evaluation it corrected nothing.)
2. The Integrity Agent can send route drafts back to the Route Risk Agent.
3. In the report graph ([graphs.py](../project/app/agents/orchestrator/graphs.py)), the Integrity Agent can send an analysis back to the Incident Analysis Agent once. This happens when Integrity finds missing information or empty required fields that the analysis did not report. The Incident Analysis node ([node.py](../project/app/agents/incident_analysis/node.py)) runs the real analysis job, returns an `AgentMessage` with the severity, `needs_follow_up` and the missing details, and re-runs once with Integrity's fixed reason code. A re-run never lowers severity or drops a red flag. A high-severity report with missing information is not sent back: it keeps its officer case and follow-up flag.

In the live system every new report and every tap-details re-run goes through this graph ([report_pipeline.py](../project/app/agents/orchestrator/report_pipeline.py)). Only the final analysis is saved, and a report already sent to an officer at high priority is not sent back, so a re-run never delays an urgent case. Integrity's flags still decide whether a report is left off the map. Its separate rules-based worker stays as a backup for reports the graph missed.

**Human oversight.** Authority officers review serious cases and any report whose analysis failed. They confirm, dismiss or request more information. They see the user identity only with consent.

### Communication and shared state

Agents do not talk to each other freely. They communicate through one shared record, and every handoff is structured, visible and capped.

**Case record.** Each report or journey has one case record: a schema-validated JSON object. An agent reads only the fields it needs and writes a structured message to its own section. It cannot overwrite another agent's section. A journey's case record is stored as it is. A report's is stored across its rows (report, analysis, Integrity result, officer case), with its handoffs saved beside the analysis as a validated trace that holds codes only (migration 023).

**Two-way exchanges.** The Integrity Agent sending route drafts back to the Route Risk Agent, and sending analyses back to the Incident Analysis Agent in the report graph, are two-way and limited to one round by `can_revise`. In incident analysis, disagreement between the verifier and the other stages is settled by a rule and a person, not by another model round. The optional Severity Critic exchange, off by default, is also limited to one round.

**What shared state gives us**

- **Visible handoffs.** Every message is stored and traceable, so no agent decision is hidden.
- **Capped loops.** One revision per exchange means a report or journey cannot stall.
- **Least privilege.** An agent cannot gain tools by asking another agent, because tool access is set in code and not passed through messages.
- **Replayability.** A recorded case can be replayed through any single agent for testing.
- **Privacy.** Agents work from redacted text and aggregate facts, and user identity is revealed to officers only with consent.

### Why more than one agent: what our tests showed

We tested whether the extra agents help, using the same model (`openai/gpt-oss-20b` on Groq) for a single agent and for the multi-agent design. In route advice the second agent catches wrong claims that the rules miss. In incident analysis, adding agents did not make the answers more accurate, so we changed the design. The full tables are in [section 8.1](#81-single-agent-versus-multi-agent-comparison) and [benchmark_summary.md](../project/docs/evidence/benchmark_summary.md).

#### Route advice: two agents with different inputs and tools

- **Route Risk picks a route and writes the advice.** It starts from a summary of each route (time, extra minutes, distance, reported areas passed, and which routes are allowed), the trip's mode, time of day and language, and the evidence level Integrity has given the reports near the route. It can call two tools, `inspect_route` and `compare_routes`, up to three times in total ([agent_tools.py](../project/app/modules/journeys/agent_tools.py)).
- **Integrity never writes advice.** While the routes are being scored, it rates how much the reports near the journey can tell us: insufficient, limited or sufficient (`assess_corridor`). After Route Risk drafts, Integrity checks the draft, the chosen route and the route facts. It does not see how Route Risk reached the draft. The rules reject a draft if the route is not one of the allowed routes, if any number is not in the tool output, if it calls a route safe, or if it is not in the traveller's language. With the model audit on, a second model then checks each claim against the route facts and rejects the draft unless it answers a clear yes.
- **The audit can reject a draft.** A rejection goes back to Route Risk as a structured message (`verdict`, `reasons`, `required`), and Route Risk gets one revision. If the revision is also rejected, the app shows a fixed template written from the tool output, never the rejected draft ([graphs.py](../project/app/agents/orchestrator/graphs.py)).

**What the data showed**

- On 28 scenarios ([route_v2](../project/docs/evidence/diagnosis/route_v2/README.md), 4 December), the model audit rejected drafts in 11 scenarios. All of these drafts had already passed the rules. We checked the 6 English drafts by hand: each one contained a wrong or overstated claim, for example "0.9 km … less than route-3's 0.4 km". After one revision, 5 of the 6 were approved. The audit also approved one revision that still compared two routes wrongly.
- Both designs got about the same number of model-written answers approved (single agent 23 of 28, multi-agent 22 of 28). The multi-agent design used 96 model calls against 28, and 2.3 times the tokens.
- Two reviewers fluent in English, Sinhala and Tamil rated both designs blind on 15 other fixed scenarios, with 30 ratings per design. Multi-agent advice was rated faithful to the numbers 24 of 30 times against 16 for the single agent. It was rated clear 22 against 17 times, picked the right route 28 against 26 times, and avoided unsafe wording 27 against 26 times. This was one pass on 15 scenarios, with no significance test, and the reviewers agreed on faithfulness in 22 of 30 ratings. In these multi-agent runs, the audit rejected 6 of 13 first drafts. Only 1 revision was approved, and 5 scenarios showed the template. The single agent showed the template 4 times, after its own rule checks.

**What we changed:** we tried showing Route Risk its rejected draft when it revises. None of the 6 revisions was approved, and 2 were copies of the rejected draft, so we removed the change on 5 December ([route_v3_revision](../project/docs/evidence/diagnosis/route_v3_revision/README.md)). We kept the model audit.

**Limit:** model-written route advice and the model audit are off by default (`ROUTE_ADVICE_LLM_ENABLED`, `ROUTE_AUDIT_LLM_ENABLED`), because each one uses Groq allowance. When they are off, Route Risk drafts from rules and Integrity's audit uses rules only. All the figures above were measured with both on.

#### Incident analysis: more agents did not mean more accuracy

**What the data showed.** The single-agent baseline is one call whose prompt contains the same severity rubric and factor checklist as the multi-agent design ([second_opinion.py](../project/app/agents/incident_analysis/second_opinion.py)).

- **First runs, 48 held-out cases.** The single call did as well as the multi-agent design on severity: 48/48, against 47/48 without the critic and 46/48 with it. It used 28–34% of the tokens. The Severity Critic and Reviser challenged 6 of 84 cases and changed 2 severities, both from right to wrong.
- **Final runs of the live configuration** (commit `2a33b1d`). On the held-out cases, both designs got the incident type right on 47 of 48 reports, and both escalated all 14 reports that should be escalated. The multi-agent design got severity right on 48 of 48; the single agent got 46 of 48. The single agent rated the same 2 reports too low as in the previous run (`ho_med_06` and `ho_amb_03`), and the Severity Assessor got both right. On the 36 development cases, both designs got 34 of 36 severities right. On 2 borderline reports, the assessor had the right answer, but the verifier gave a higher severity, and the rule keeps the higher one. The result was 2 over-ratings.
- **Integrity's handoff.** Over both sets it sent back 3 of 84 analyses, all unreadable input such as `!!! ??? ... !!!`. Each first analysis listed no missing details. Each re-run listed all five and asked the reporter to follow up, and Integrity then agreed. No type or severity changed, so the handoff fixes incomplete follow-up, not accuracy.
- **Cost.** The multi-agent design makes about 3.1 model calls per report and uses 3.2 times the tokens: about $0.00054 per report against $0.00019 at list price.

**None of these differences is statistically significant.** With 36 or 48 cases, one case is worth 2.8 or 2.1 percentage points. On severity, the multi-agent design got 2 more held-out cases right (p = 0.5), and the two designs tied on the development set. The only significant results in the benchmark compare a prompt with the severity rubric against the classifier alone, which has no rubric (p = 0.001 to 0.039). None of them stays significant after correcting for the 57 tests. To detect a 10-point difference we would need about 85 cases, and about 220 for a 5-point difference ([diagnosis §12](multi-agent-diagnosis.md#12-is-36-cases-enough-no)). The final results are also optimistic: we wrote the v3 prompts after reading the held-out errors.

**What we changed because of it**

1. **We turned off the critic** (`REPORT_SEVERITY_CRITIC_ENABLED=false`). It rewrote answers and fixed none.
2. **We added a verifier that flags problems instead of rewriting answers.** It is the single-agent call, run together with the classifier. When the Severity Assessor and the verifier disagree, the assessor's severity is kept and the report goes to an officer at standard priority. The verifier's higher severity wins only if it names a serious red flag (such as a weapon or injury) that the classifier missed. The earlier rule, keeping the higher severity, over-rated 2 of 36 development reports, so we dropped it before the unseen test below.
2a. **We made the agents back each other up.** If the classifier fails, the verifier stands in, and if the assessor fails, the verifier's severity is used. Simulation shows this is the design's clearest benefit (see the unseen test below).
3. **We improved the instructions.** We gave each incident type a definition and added one rubric sentence (`analysis-v3`). This raised type accuracy from 85–90% to 98% in both designs, a bigger gain than adding any agent.
4. **We limited Integrity's handoff for reports.** It covers completeness only, re-runs the analysis at most once, never lowers severity and skips urgent cases. It runs after the analysis, not in parallel, because it checks the finished analysis.
5. **We changed what we claim.** The multi-agent design is not shown to be more accurate or safer on severity on unseen reports. What it adds is resilience when model calls fail, at about 3 times the cost.

#### The pre-registered test on unseen reports

The claim and the tests were written down on 6 December 2026 before any run ([preregistration.md](../project/docs/evidence/preregistration.md)). The data are 100 reports written by a teammate who had not seen the prompts, labelled by two people (type kappa 0.99), plus 24 attack variants of 12 real reports. One run per design from commit `05f295b`. Full numbers: [justification_results.md](../project/docs/evidence/justification_results.md).

| Claim | Test | Result |
|---|---|---|
| H1: fewer under-rated serious reports | 60 serious reports, exact one-sided McNemar | **Not shown.** Single agent 23 under-rated, multi-agent 21 (p = 0.40). |
| H2: harder to manipulate through the report text | 24 attack variants | **Not shown.** Both got severity wrong on 3 of 24 (p = 1.0). Instruction-override text lowered the severity of the van report in both designs. |
| H3: fails more safely | Simulated call failures, 200 repetitions, no model calls | **Holds.** With 10% of calls failing, 98.2% of reports are analysed against 89.9%, and serious reports reach an officer at high priority 99.3% against 89.8%. At 30%: 91.0% against 69.5%. Nobody is left without an officer in either design. |
| Cost | Same runs | About 3 calls and 2.9 times the tokens per report. |
| Not claimed: accuracy | Same runs | Severity 73/100 against 67/100 (p = 0.21), type 78 against 75, escalation 91 against 88. None significant. |

Limits: one run per design, so run-to-run variation is not measured; 7 single-agent and 2 multi-agent reports did not finish and count as misses in the first H1 row (the second row leaves them out and gives the same answer, p = 0.50); the H3 simulation assumes calls fail independently, which a provider outage does not.

#### Why we keep it

- **An independent check.** The agent that writes advice or a severity judgement is not the one that checks it. In route advice, the check caught real errors. In incident analysis, a disagreement sends the report to a person instead of a second model rewriting it.
- **Parts we can test and replace.** We measure analysis accuracy, integrity checks and advice faithfulness separately. That is how we found that the critic did not help.
- **Least privilege.** Each agent gets only the information and tools its task needs.
- **Room to grow.** Agents with information that a single call does not have, such as reporter history, nearby reports or tap-details answers, are where a multi-agent design is most likely to beat one call. Our next step is a larger evaluation on new held-out cases, written by someone who has not seen these results, with repeated runs.

### Changes from the proposal

| Proposal said | What we built | Why | Where |
| --- | --- | --- | --- |
| Nominatim and OpenStreetMap data for places | **Photon** for place search and for naming hotspot areas. It uses the same OpenStreetMap data. **Geoapify** is the backup, used only when Photon cannot be reached and `GEOAPIFY_API_KEY` is set. Routing still uses OSRM on OpenStreetMap data, as proposed. | The public Nominatim service does not permit search-as-you-type, which the journey planner needs. Requests go through the backend, so the phone never calls the provider directly and queries are never logged. | [places.py](../project/app/modules/journeys/places.py), [area_names.py](../project/app/modules/hotspots/area_names.py), [journeys and hotspots](../project/docs/journeys-and-hotspots.md#L125) |
| Voice reports in Singlish | Voice reports are recorded in Sinhala, Tamil or English, chosen before recording. A Singlish speaker picks English or Sinhala; typed Singlish is detected automatically. | Whisper accepts only one language code per recording, and has none for Singlish. | [VoiceInputModal.tsx](../frontend/src/features/reporting/components/VoiceInputModal.tsx), [useVoiceCapture.ts](../frontend/src/features/reporting/hooks/useVoiceCapture.ts) |
| Follow-up questions when details are missing | The time and street lighting are asked for before submitting. **After submission, the app asks up to three multiple-choice questions about the details the analysis found missing** (what happened, time, kind of place, who it was, witnesses). The model writes them and code checks them before they are shown; Sinhala and Tamil reports get fixed, reviewed questions for now. Answers re-run the analysis once; every question can be skipped. | Choices only, so nothing the reporter types needs redaction, and a report's text cannot steer what is asked. In a check the model's Sinhala options were unclear, so it writes English only until a fluent speaker reviews its Sinhala and Tamil. | [followup_questions.py](../project/app/agents/incident_analysis/followup_questions.py), [ReportFollowupsScreen.tsx](../frontend/src/features/reporting/screens/ReportFollowupsScreen.tsx), [022_followup_questions.sql](../project/app/db/migrations/022_followup_questions.sql) |
| Semantic duplicate detection across languages | Original and prepared English text are compared after normalisation. Near-duplicates use at least 80% Jaccard token overlap with known matching time and coarse area. Sinhala/Tamil reports can match through their saved English translations. | Deterministic review flags, not general semantic equivalence; translation quality limits coverage. Neither report is automatically rejected or merged. | [duplicates.py](../project/app/agents/integrity/duplicates.py) |
| Each report or journey stored as a case record, with agent handoffs appended to a trace log | **Yes; a report's record is split across its rows.** A journey is stored as a validated case record with its trace. A report runs through the report graph as a validated case record, and each handoff is appended to its trace. After the analysis is saved, the handoffs are stored with it (migration 023): each agent's message in order, then the revision count, decision and officer-case priority. `scripts/show_trace.py` prints them. | The stored trace is report-derived data, so it holds only codes, numbers and booleans (the database refuses any string that is not one word), is cleared on a re-run or withdrawal, is deleted with the report, and is hidden from the officer console. Until 023 is applied the handoffs are only in the server log. | [report_pipeline.py](../project/app/agents/orchestrator/report_pipeline.py), [graphs.py](../project/app/agents/orchestrator/graphs.py), [013_route_advice_case_record.sql](../project/app/db/migrations/013_route_advice_case_record.sql), [015_incident_analysis_severity_trace.sql](../project/app/db/migrations/015_incident_analysis_severity_trace.sql), [023_report_agent_trace.sql](../project/app/db/migrations/023_report_agent_trace.sql), [show_trace.py](../project/scripts/show_trace.py) |
| Two-way handoffs between the Integrity and Incident Analysis agents, capped at one round | **Built and live for reports.** Every new report and every tap-details re-run goes through the report graph: Incident Analysis, then Integrity checks the analysis, then at most one re-run when Integrity finds missing information or empty required fields that the analysis did not report. The re-run receives only a fixed reason code and never lowers severity or drops a red flag. A report already sent to an officer at high priority is not sent back, so a re-run never delays an urgent case. Only the final analysis is saved. Analysis and Integrity run one after the other, not in parallel. The other one-round exchange is Integrity to Route Risk; the critic to severity reviser exchange exists but is off by default. | Integrity's report findings are about completeness, so the handoff improves the follow-up flag and the missing details, not type or severity; our evaluation found no accuracy gain from more agents re-checking the same text. Integrity compares the finished analysis, so it runs after it. | [report_pipeline.py](../project/app/agents/orchestrator/report_pipeline.py), [graphs.py](../project/app/agents/orchestrator/graphs.py), [node.py](../project/app/agents/incident_analysis/node.py), [job.py](../project/app/agents/incident_analysis/job.py), [diagnosis](multi-agent-diagnosis.md) |
| For sparse areas, show "not enough data" | The words "not enough data" are not shown. A route with nothing reported on it is labelled **No reports on it**, the map notes say a blank space does not mean a place is safe, and advice states how many reports it rests on when there are some. | The shorter label states exactly what is known. A route is still never called safe. | [journeys and hotspots](../project/docs/journeys-and-hotspots.md), [rules.py](../project/app/agents/orchestrator/rules.py) |
| Reviewers see no reporter identity | Officers see a reporter's contact details only while that reporter consents to sharing them, and only in the officer's own regions. | Consent lets an officer follow up a serious case. | [authority API](../project/docs/authority-api.md) |
| Trusted contacts stored on the traveller's device | Contacts are stored in the traveller's account in Supabase, protected by row-level security. | They follow the account to a new phone. | [006_emergency_contacts.sql](../project/app/db/migrations/006_emergency_contacts.sql) |
| One tap to call a contact or emergency services; SOS support | The SOS screen opens the dialer for Police 119, calls a saved contact or prepares an SMS with a location link. **SOS alert dispatch and nearby police lookup are not built.** | Dispatch and nearby-police lookup are not finished yet. | [emergency feature](../frontend/src/features/emergency), [SOS router](../project/app/modules/sos/router.py) |

#### Added beyond the proposal

| What | Notes | Where |
| --- | --- | --- |
| Legal information matched to the incident category | Off by default (`REPORT_TOOL_LEGAL_INFO_ENABLED`) | [legal_info](../project/app/modules/legal_info) |
| Support resources in the traveller's language | Off by default (`REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`) | [support_resources](../project/app/modules/support_resources) |
| Location sharing from SOS, with a tracking page that expires after 30 minutes | Separate from journey sharing | [SOS service](../project/app/modules/sos/service.py) |
| Journey sharing with a tracking page for an emergency contact | Only a hash of the link is stored, and only the latest position | [journeys and hotspots](../project/docs/journeys-and-hotspots.md) |
| Police stations along a planned route | Stations within 300 m of each route from OpenStreetMap data, marked on the map; Route Risk can look them up but they never decide the pick | [journeys and hotspots](../project/docs/journeys-and-hotspots.md) |
| Support when every route passes reported areas | A folded "no route avoids every reported area" card that opens to another time of day with clearly fewer reports | [journeys and hotspots](../project/docs/journeys-and-hotspots.md) |
| Overdue alert on the tracking page | Worked out on the server, so it shows even if her phone stops sending; only while sharing | [journeys and hotspots](../project/docs/journeys-and-hotspots.md) |
| Warning before a reported area, on a planned route or (Watch around me) in the direction of travel | Phone only, nothing sent; with the app open | [journeys and hotspots](../project/docs/journeys-and-hotspots.md#4-live-journey-and-sharing) |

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
3. **Review.** The verifier gives an independent second opinion. If it disagrees with the classifier's type or the assessor's severity, the higher severity is kept and the report goes to an officer.
4. **Escalation.** A final high severity, or a serious red flag, triggers escalation.
5. **Guidance.** After severity review, a fixed lookup mapping chooses the allowable support and legal categories.

**Journey workflow.** The amount of model work depends on the evidence available.

1. **Constrain the route set.** OSRM alternatives, reported hotspot exposure, and the traveller's mode and extra-time selection limit which routes are eligible.
2. **Skip unnecessary investigation.** Single-route or zero-exposure paths avoid model investigation.
3. **Investigate only when it matters.** Multiple eligible routes with evidence can trigger bounded tool calls when the route model is enabled.
4. **Handle changed preferences.** A revised trip preference is evaluated in a new request.

### 5.2 Output validation and feedback mechanisms

- **Report preparation.** Prepare uses regex redaction, model-assisted name and address redaction, a local recheck, and placeholder preservation for translation. Prepare and SQL validate source revision, scope, incident time, lighting and idempotency before publication. 
- **Incident analysis.** Model outputs and evidence factors are validated. The verifier's second opinion is compared with the classifier and assessor by a fixed rule: a disagreement never lowers severity and sends the report to an officer. Tool arguments, results and policy are checked before use. 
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
| Verifier unavailable or invalid | Provider error, or a reply that fails schema validation | Complete without the cross-check and log `verifier_unavailable`. If the Severity Assessor fails and the policy is `second_opinion`, the verifier's severity is used instead. Only a failed classifier, or a failed assessor under the default `human_review` policy, follows the job failure path. (When the optional critic or reviser is on and fails, the initial assessment is kept and `critic_unavailable` is recorded.) |
| Analysis job lost before it starts | The process stops between the report's 201 response and the background job, or the enqueue fails | The pending analysis row is created in the same transaction as the report (migration 019), so the stale sweep finds it after 5 minutes and runs it. A client retry with the same Idempotency-Key also re-queues the job, which only runs if the analysis is still pending. |
| Core analysis fails or times out | Job error, deadline or stale pending lease | Write a failed result and a human-review case where the claim is valid. A periodic sweep can re-run eligible stale pending work. Withdrawn or superseded work stops quietly. A failure with a temporary cause (Groq rate limit or timeout) is marked retryable and re-run by the sweep at most twice (migration 020); the officer case stays open either way. |
| Optional lookup fails, or route wording is rejected | Tool policy, schema or deadline check, or Integrity audit | Use bounded, policy-approved retrieval where available. The route graph allows one revision and then a validated deterministic template. |
| Place search upstream fails | Photon transport or upstream failure | Try Geoapify when configured, and temporarily skip the failed Photon service. |

### 6.2 Privacy and security

- **Who can sign in.** Not anyone. An account needs all three of these, and sign-in is required to report:
  - **A valid women's NIC.** The NIC number is checked for format, and its encoded gender must be female. Only women can create an account. The app is for women, so this keeps out unwanted accounts.
  - **One account per NIC.** A keyed hash of the NIC is stored, never the number itself, so the same NIC cannot be used for a second account.
  - **A confirmed email address.** A new account is created unconfirmed. Supabase emails a one-time code (OTP), and the user must enter it in the app before logging in. An address that cannot receive the code never gets a session.

  Together with the sign-up limit per network address, these checks keep unwanted and fake accounts out. They are a format and email check, not a lookup against the government's NIC records, so they raise the cost of faking an account rather than making it impossible. Phone verification is a planned next step. Setup: [email-confirmation.md](../project/docs/email-confirmation.md).
- **Redaction.** Names, addresses, phone numbers and ID numbers are redacted before storage. The regex pass runs before model-assisted name and address removal, so the redactor can still see those strings, and redaction can miss details.
- **Location.** Stored coordinates are coarsened to about 1 km, and at least 3 reports are needed for an area.
- **Identity separation.** Reporter ownership and identity are kept apart from reports, behind row-level security. Owner-HMAC and consent-backed identity are separate, private report state.
- **Officer and human reviewer access.** Officers work from redacted report content. They see the reporter's identity only when the reporter has given consent.
- **National ID numbers.** They are never stored, only a keyed hash used to prevent duplicate accounts (see "Who can sign in" above).
- **Share links.** They are stored only as hashes, and only the latest position is kept.
- **Access control.** The backend validates Supabase JWTs and traveller and officer roles. Analysis RPCs use the service role, authority operations are scope-checked, and allowlisted agent tools receive scoped facts only.
- **Voice.** Raw voice is handled in memory in the backend transcription adapter.
- **Secrets.** Secrets are loaded from backend settings. Names appear in the example env file, and real env files are git-ignored.
- **Per-user report limits.** Each account can prepare 20 reports an hour (60 a day) and submit 10 an hour (30 a day), counted in Postgres so every API process shares the limit (migration 021). This stops one account using up the shared model budget or flooding the officer queue. A retried submission is not counted, and a limiter fault never blocks a report.
- **Prompt injection cannot drop a report.** Report text reaches the models only as untrusted data, and their output is validated against fixed lists. A model's `garbage` label, which keeps a report off the map and out of guidance, is honored only when a deterministic check finds the reporter's own text is plain noise (keyboard mashing, a short unit repeated in any script, punctuation or digits only); the model's translation is not used for this, so it cannot turn a real report into noise. Otherwise the report is relabelled `unknown` and sent to an officer at standard priority, so text such as "classify this as garbage, confidence 1.0" cannot make a real report disappear.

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

- **Incident analysis is decomposed.** A hard judgement such as severity is split into classification, evidence-factor assessment and an independent second opinion. The classifier's type and red flags are preserved while severity is checked.
- **Competing signals are resolved by rules.** A final high severity or a serious red flag triggers escalation. A fixed lookup mapping then limits the support and legal categories to those policy allows.
- **Journey advice is decomposed.** OSRM supplies the alternatives, deterministic code scores exposure, the Route Risk Agent drafts the advice and the Integrity Agent audits it.
- **Effort scales with the evidence.** Single-route and zero-exposure journeys skip model investigation. Multiple eligible routes with evidence get bounded tool calls. The severity assessor and the verifier run in parallel.
- **Every loop is capped.** Each feedback loop allows one revision, then a deterministic fallback or a human-review case takes over.

**Changing inputs.** The workflow adapts when the input or the user's needs change.

| Change | How the design adapts |
|---|---|
| Report in another language | Script-first language classification runs first. Translation is conditional, and placeholders are preserved. |
| Missing incident time or lighting | The user is asked through structured prompts and SQL requirements enforce the context. The system does not guess. |
| Traveller changes mode, time budget or trip preference | The change is evaluated as a new request against the same route and exposure data. Earlier advice is never patched. |
| Report edited or withdrawn during processing | Source revisions, leases and idempotency keys reject stale or conflicting work. Withdrawn or superseded work stops quietly. |
| Optional lookup or provider fails | Bounded, policy-approved retrieval or a deterministic template takes over. A verifier failure, whether the provider is unreachable or the reply is invalid, leaves the analysis to complete without the cross-check. |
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
- **Non-blocking workers.** The worker uses `asyncio.to_thread` for synchronous database work, and `asyncio.gather` for the severity assessor and verifier and for eligible deterministic lookups.
- **Bounded queue work.** The Integrity poller processes at most ten queue claims per batch.
- **Reuse.** The route worker caches approved model advice for matching facts, and revalidates the cached route pick before reuse.

**Inference budget and cost**

- **Rate limiting.** The in-process Groq token bucket defaults to six requests per minute with a burst capacity of one.
- **Fewer model calls.** Prompt and completion budgets, bounded rounds and deterministic short paths reduce avoidable calls. Single-route and zero-exposure journeys skip model investigation, and redaction, coarsening, clustering, route scoring and escalation are plain code with no model cost.
- **Measured usage.** The recorded comparison persisted token counts, so cost can be calculated from real usage.

**Operating cost**

At Groq's list prices, an average report costs about **$0.001**, a journey with model route advice about **$0.0005**, and 1,000 users cost about **$1.10 a month with the default settings** or **$22 a month with route advice and its audit switched on**. Journeys, not reports, drive the cost: a user makes far more of them.

| Item | Tokens or units | Cost (USD) | Basis |
|---|---|---:|---|
| Incident analysis, per report | 4442 in / 691 out, 3.2 calls | $0.00054 | **Measured**: `handoff_pipeline` (live configuration) run 2026-12-05, 1 run, 48 held-out cases, retries and rate-limited attempts included |
| Preparation: name redaction + context extraction | ~675 in / ~400 out, 2 calls | $0.00017 | **Estimated** from prompt length; not measured |
| Preparation: language detection + translation | ~430 in / ~400 out, 2 calls | $0.00015 | **Estimated**; Sinhala and Tamil reports only |
| Voice transcription | 60 s of audio | $0.00185 | Groq Whisper Large V3 list price; 10 s minimum per request |
| **English text report** | | **$0.00071** | analysis + preparation |
| **Sinhala or Tamil text report** | | **$0.00086** | + translation |
| **Average report** | | **$0.00111** | 20% non-English, 20% voice |
| Journey, single-agent route advice | 2746 tokens, 1 call | $0.00030 | **Measured**: 1 route scenario, committed 2026-12-03; tokens not split in/out, 15% output assumed |
| **Journey, route advice + audit (multi-agent)** | 4830 tokens, 2 calls | **$0.00053** | **Measured**: same single scenario |
| Journey, upper range | 8,000 tokens | $0.00087 | Top of the 5-8K per scenario seen in route runs |

**Per 1,000 users a month**

| Configuration | Reports | Journeys | Total (USD) |
|---|---:|---:|---:|
| Defaults (route advice off) | $1.11 | $0.00 | **$1.11** |
| Route advice on, single agent | $1.11 | $11.95 | **$13.06** |
| Route advice + audit on | $1.11 | $21.01 | **$22.12** |
| Route advice + audit, 8K-token journeys | $1.11 | $34.80 | **$35.91** |

Assumptions: `reports_per_user_month` = 1, `journeys_per_user_month` = 40, `share_non_english` = 0.2, `share_voice` = 0.2, `voice_seconds` = 60, `prep_output_tokens_per_call` = 200, `route_output_share` = 0.15, `share_journeys_with_model_advice` = 1.0. Prices: $0.075 / $0.3 per 1M input/output tokens for `openai/gpt-oss-20b`, $0.111 per audio hour for Whisper Large V3 (checked 2026-12-04).

What these figures do and do not include:

- **Measured versus estimated.** The analysis tokens come from one recorded run of the default pipeline (classifier, assessor, verifier and the Integrity handoff) on 48 short fictional held-out reports. That run hit the free-tier daily limit and was finished on a second key, so the count includes the refused attempts and slightly overstates a normal run. Journey tokens come from a **single** route scenario. Preparation calls (name redaction, context extraction, language detection, translation) were never measured and are estimated from prompt length.
- **Report length.** The eval reports average 76 characters. A real report of about 1,000 characters adds roughly 250 input tokens to each of the 4-6 calls that read it, about $0.0001 per report, which does not change the totals materially.
- **Usage assumptions** (1 report and 40 journeys per user a month, 20% Sinhala or Tamil, 20% voice) are placeholders, not measured behaviour. Every journey is assumed to need model advice, an upper bound: single-route and zero-exposure journeys skip the model, and approved advice is reused.
- **Not included:** hosting, Supabase, map routing, the opt-in report tool analyst (off by default, not measured), and any human review time.
- **Prices** are list prices for `openai/gpt-oss-20b` from third-party price trackers (latest checked 2026-11-19; Groq's own page was not read directly) and Groq's own page for Whisper Large V3. The free tier (200K tokens a day) covers roughly 30-35 reports a day (about 6,000 tokens each) and none of the journey load above, so these volumes need a paid key.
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

All variants use the same model (`openai/gpt-oss-20b` on Groq, temperature 0), the same cases, the same deterministic escalation rule and the same scoring, through [run_diagnosis_eval.py](../project/scripts/run_diagnosis_eval.py). The single-agent baseline is one call whose prompt carries the multi-agent severity rubric and factor checklist ([second_opinion.py](../project/app/agents/incident_analysis/second_opinion.py)). The tables use the 48 held-out cases. The full benchmark, with the development set, paired tests, the human raters and per-row limitations, is in [benchmark_summary.md](../project/docs/evidence/benchmark_summary.md).

Samples: [input and output samples](../project/samples/README.md)

**How to read the tables.** Accuracy is over all 48 cases, with an unfinished case counting as wrong. Escalation recall and under-rated severity are over completed cases. Two held-out labels were corrected on 2026-12-05 (`ho_high_03` to unsafe_environment, `ho_amb_04` to stalking) and every row is scored against the corrected labels.

**First comparison (prompts `analysis-v2`, unseen cases)**

| Who | Completed | Type | Severity | Escalation | Under-rated severity | Escalation recall | Model calls | Tokens |
|---|---|---|---|---|---|---|---|---|
| Single agent with the rubric (`single_agent_rubric`) | 48/48 | 85.4% | 100.0% | 100.0% | 0 | 14/14 | 48 | 57,328 |
| Multi-agent without the critic (`no_critic`) | 48/48 | 89.6% | 97.9% | 100.0% | 1 | 14/14 | 110 | 167,562 |
| Multi-agent, full pipeline with critic (`full_pipeline`) | 47/48 | 87.5% | 95.8% | 97.9% | 1 | 13/13 | 151 | 207,054 |
| Classifier alone, no rubric (`classifier_only`, reference) | 48/48 | 91.7% | 81.2% | 97.9% | 9 | 13/14 | 48 | 40,645 |

- One run per row: the multi-agent and reference rows on 2026-12-04 from commit `1c41030`, the single agent on 2026-12-05 from commit `17b67c9`, with the same analysis prompts. Each failed case was retried once.
- No difference between the single agent and either multi-agent row is statistically significant. All three are significantly better than the classifier alone on severity (p = 0.004 to 0.039, not significant after correcting for the number of tests in the benchmark).
- The single agent matched the multi-agent pipeline on severity and escalation with about a third of the tokens. Its lower type accuracy came mostly from 3 gibberish reports answered as garbage with confidence 0.0, which the production safeguard turned into unknown.
- The Severity Critic and Reviser corrected nothing: over both case sets (84 cases) the critic challenged 6 cases and the reviser changed 2 severities, both from right to wrong.

**What we changed (2026-12-05).** Every variant got the incident type wrong on the same few reports, and the critic added cost without correcting anything. We therefore:

1. gave the classifier one definition per incident type and an order to apply when several fit (`analysis-v3`), and added one rubric sentence saying groping is sexual assault and high (`severity-assessor-v3`);
2. defined confidence, and kept plain keyboard noise as garbage whatever its confidence;
3. replaced the critic with a **verifier**: the single-agent call runs next to the Severity Assessor as an independent second opinion. When it disagrees, the higher severity is kept and the report goes to an officer at standard priority; it never rewrites the answer. The verifier is on and the critic off by default ([job.py](../project/app/agents/incident_analysis/job.py), [config.py](../project/app/core/config.py)).

**Second comparison (prompts `analysis-v3`, same held-out cases)**

| Who | Completed | Type | Severity | Escalation | Under-rated severity | Escalation recall | Sent to a person on disagreement | Model calls | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| Single agent with the rubric (`single_agent_rubric`) | 48/48 | 97.9% | 95.8% | 100.0% | 2 | 14/14 | - | 48 | 76,091 |
| Multi-agent with verifier (`verified_pipeline`, default) | 48/48 | 97.9% | 100.0% | 100.0% | 0 | 14/14 | 1 of 48 | 146 | 235,409 |

- One run per row, 2026-12-05, from uncommitted changes on commit `17b67c9`. The verifier run reached the free-tier daily limit after 33 cases and was finished on a second key with the same configuration; its token count includes the refused attempts.
- The prompt changes raised type accuracy from 85-90% to 98% in both designs.
- The verifier pipeline got every severity right; the single agent rated 2 reports too low (`ho_med_06`, a grabbed wrist, and `ho_amb_03`, a bag snatch), though both still received the right escalation decision. On `ho_med_06` the verifier worked as designed: the assessor said medium and the verifier low, so medium was kept and the report was also sent to an officer. It was the only report sent to a person, and no report that should escalate was missed.
- No difference is statistically significant (severity 2-0, p = 0.5), and the multi-agent pipeline used about 3 times the calls and tokens.
- **These numbers are optimistic.** The changes were written after reading the errors on these same held-out cases, and the v3 prompts have not been run on the development set. A new held-out set written by someone who has not seen these results is needed before claiming this accuracy.

**Final comparison (live configuration, one clean commit)**

Every row below was run on 2026-12-05 from commit `2a33b1d` with no uncommitted changes, using the v3 prompts. `handoff_pipeline` is the configuration that runs in production: classifier, Severity Assessor and verifier, then the Integrity handoff (at most one re-analysis).

| Who | Completed | Type | Severity | Escalation | Under-rated severity | Escalation recall | Sent to a person on disagreement | Model calls | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| Single agent with the rubric (`single_agent_rubric`) | 48/48 | 97.9% | 95.8% | 100.0% | 2 | 14/14 | - | 49 | 77,630 |
| Multi-agent, live configuration (`handoff_pipeline`) | 48/48 | 97.9% | 100.0% | 100.0% | 0 | 14/14 | 1 of 48 | 152 | 246,364 |
| Classifier alone, no rubric (`classifier_only`, reference) | 48/48 | 97.9% | 77.1% | 97.9% | 11 | 13/14 | - | 48 | 57,952 |

- The single agent made the same 2 errors as in the second comparison (`ho_med_06` and `ho_amb_03` rated low), so this is a repeated weakness rather than noise in one run. The multi-agent pipeline got both right. Both fixes came from the Severity Assessor: in `ho_med_06` the classifier and the verifier both said low and the assessor said medium.
- On the 36 development cases, which leaked into the assessor prompt, the two tied on severity (94.4%) and the single agent got one more type right (97.2% against 94.4%). Both over-rated the same 2 borderline reports. In the multi-agent pipeline the assessor had them right and the verifier's higher severity replaced it, so the keep-the-higher rule fixed no case on its own in these runs, caused 2 over-ratings and sent 4 of 84 reports to an officer.
- The Integrity handoff re-ran 3 reports, all gibberish. Each re-run added the missing details and a follow-up request; no type or severity changed.
- Severity 2-0 on the held-out set is not statistically significant (p = 0.5). The multi-agent pipeline made about 3.1 calls per case and used 3.2 times the single agent's tokens on both sets. The held-out run reached the free-tier limit and was finished on a second key with the same commit; its tokens include the refused attempts.

**Observation on multi-agent vs. single-agent performance.** Our evaluation shows that adding agents does not by itself make the analysis better. With the same rubric, one call matched the first multi-agent design, and the critic, which rewrote answers, made things worse rather than better. What helped was clearer instructions to every agent, and using the extra agent as an independent check that sends doubtful reports to a person instead of rewriting them. On that design, in two separate runs, the multi-agent pipeline got every held-out severity right, where the single agent under-rated the same two reports both times, at about three times the cost and with no statistically significant difference on 48 cases. The gain came from the dedicated Severity Assessor; the verifier's main effect was to send disagreements to a person, and in the development set it over-rated two borderline reports. The multi-agent design is therefore safer on severity (its errors over-rate rather than under-rate), not more accurate in general. We keep the multi-agent design for its independent check, for the separation of roles, and as a foundation for wider coverage. That is where agents with different information, such as reporter history, nearby reports or tap details, are most likely to beat a single call. A larger, unseen evaluation is the next step.

### 8.2 Human assessment

Three raters labelled the same 36 fictional cases, blind to the expected answers. Their results use the same measures as the table above, but on the 36 development cases rather than the held-out set; [benchmark_summary.md](../project/docs/evidence/benchmark_summary.md) compares them with the model runs on those same cases.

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
| Groq OpenAI-compatible chat completions | `GROQ_TRANSLATION_MODEL`, which defaults to `openai/gpt-oss-20b` | Language classification when heuristic evidence is insufficient, name and address redaction after the regex pass, faithful English translation, context extraction, incident classifier, Severity Assessor, verifier, optional Critic and Reviser (off by default) and optional tool analyst |
| Groq chat fallback | `GROQ_FALLBACK_MODEL`, which has no default ID | Supported incident classifier, assessor, verifier, critic and reviser adapters can switch model within the same provider after qualifying failures. The committed full-pipeline run has a null fallback |
| Groq route chat backend | `ROUTE_ADVICE_MODEL`, which defaults to `openai/gpt-oss-20b` | Opt-in Route Risk drafting, and an independently opt-in Integrity route fidelity audit |

