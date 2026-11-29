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

- About 1 in 3 women (840 million) have experienced physical or sexual partner violence or non-partner sexual violence in their lifetime [1].
- Fewer than 40% of women who experience violence seek help, and fewer than 10% of those go to the police [2].
- In Sri Lanka, a UNFPA study of 2,500 women and girls aged 15 to 35 found that about 90% had experienced sexual harassment on public buses and trains, and about 4% sought police help [6, 7].
- Only 39 countries have laws against sexual harassment in public spaces, against 151 with workplace harassment laws [2].
- A study of female university students in Delhi estimated they accept about 27 extra travel minutes a day for a safer route (World Bank, Borker, 2021).

**Why it is still unsolved:** reports are rare, unchecked and not decision-ready. A traveller cannot tell whether an area is quiet or simply under-reported.

**Users:** women and girls travelling on foot or by car; reporters, who need privacy; and authorities, who need area-level evidence.

## 2. Solution

1. **Collect reports safely.** Personal details are removed before analysis; reporters choose whether to be identified.
2. **Check them.** Agents assess each report, duplicate and spam checks flag problems, and serious cases go to a human officer.
3. **Support journey decisions.** Routes are compared by reported exposure and time, with advice that is audited before it is shown.

SafeStep never says a place or route is safe. It can only say which option has the lowest reported exposure.

## 3. Multi-agent design

### Agents and responsibilities

| Agent | Responsibility | Receives | Produces |
|---|---|---|---|
| Incident classifier | Understand the report | Redacted source and English text | Type, red flags, summary, confidence |
| Severity Assessor | Judge severity from observable facts | Redacted text, type, red flags | Seven evidence factors, severity, confidence |
| Severity Critic | Challenge the assessment | Text and assessments | Agree, or a reason to change |
| Severity Reviser | Answer the challenge, once | Text, assessments, critique | Revised severity |
| Route Risk | Weigh time against reported exposure and advise | Route facts it looks up with its own tools | Chosen route and advice |
| Integrity | Judge the evidence around a journey and audit advice | Area facts and the draft | Evidence quality; approve or reject with reasons |

The first four form **Incident Analysis**. Integrity also runs rule-based duplicate and spam checks on new reports.

### Communication and shared state

- Each agent writes only its own result. Code passes it to the next agent.
- Journeys use a LangGraph state graph with a validated case record; the evidence assessment runs in parallel with the drafting.
- Report analysis is run by a background job that passes typed results between the agents.
- Both feedback loops are limited to **one revision**, so agents cannot loop.

### How decisions and conflicts are resolved

| Conflict | Resolution |
|---|---|
| Critic disagrees with the severity | One revision, then reviewed once more |
| Low confidence in the severity | Three further assessments, which the critic weighs |
| Integrity rejects route advice | One revision; if still rejected, text built from route data |
| An agent recommends a route the rules do not allow | Rejected |
| High severity or serious red flag | Code sends it to an officer; no agent can override this |

### Human oversight

Authority officers review serious cases and any report whose analysis failed. They confirm, dismiss or request more information, with a written reason kept in an append-only log. They see the AI summary labelled as an estimate, never the report text, and see identity only with consent.

### Why more than one agent

- The one who writes advice or a severity judgement is not the one who checks it.
- Each part can be tested and replaced on its own.
- Each agent has only the information and tools its task needs.

Whether this gives **measurably** better results than a single agent is tested in section 6.

## 4. Technology choices

| Need | Choice | Why | Trade-off |
|---|---|---|---|
| Backend | Python, FastAPI | Typed APIs, strong AI libraries | One service to scale |
| Agent workflow | LangGraph, Pydantic | Explicit steps and validated messages | Report job is plain async code |
| Language model | `openai/gpt-oss-20b` on Groq | Open-weight, fast, tool calling | Free-tier rate limits; Sinhala and Tamil quality unverified |
| Database and sign-in | Supabase (Postgres) | Authentication and row-level security | Migrations applied by hand |
| Routing | OSRM, self-hosted optional | Open data, walking and driving | No live traffic |
| Place search | Photon, optional Geoapify backup | Allows search-as-you-type | Public service limits |
| Clustering | scikit-learn DBSCAN | Finds dense groups without a preset count | Needs at least 3 reports |
| Mobile | Expo, React Native | One code base for Android and iOS | No background location |
| Web | React, Vite | Light console for officers | |

Deterministic work (redaction patterns, location coarsening, clustering, route scoring, escalation) is plain code, so it is testable and costs no model calls.

## 5. Reliability, security, observability and scale

**Reliability.** Model calls have deadlines, bounded retries and a rate limiter. Outputs are validated against schemas. Every agent path has a fallback: a human case for failed analysis, rule-written text for failed advice.

**Privacy and security.**
- Names, addresses, phone numbers and ID numbers are redacted before storage. Redaction can miss details.
- Locations are coarsened to about 1 km; at least 3 reports are needed for an area.
- Reporter ownership and identity are kept apart from reports, behind row-level security.
- National ID numbers are never stored, only a keyed hash used to prevent duplicate accounts.
- Share links are stored only as hashes; only the latest position is kept.
- Secrets stay in `.env` on the backend.

**Observability.** Route advice stores a trace of agent messages and tool calls, and a recorded journey can be replayed through one agent. Report analysis records fixed reason codes without report text. The evaluation records calls, tokens and time.

**Scale and cost.** Modules talk through shared schemas, so agents, models and tools can be replaced. Country behaviour is configuration. Current limits: background jobs are not a durable queue, route advice reuse is per process, and the model's free tier allows about a comparison or two of AI advice per minute. More traffic needs a paid model tier, a job queue and a hosted router.

## 6. Evaluation

36 fictional report cases with expected type, severity and escalation, mostly English. Three variants run on the same cases and model: a single agent (classifier only), classifier with assessor, and the full multi-agent pipeline. People label the same cases blind.

- Results: [benchmark summary](../project/docs/evidence/benchmark_summary.md)
- Cases: [cases.jsonl](../project/tests/eval/cases.jsonl). Sinhala and Tamil cases are not translated first in this test, unlike in the app
- Run: from `project/`, `python scripts/run_eval.py`, then `python scripts/human_benchmark.py score`
- Samples: [input and output samples](../project/samples/README.md)
- Human raters: [instructions](../project/docs/evidence/human/instructions.md)
- Automated tests: backend `pytest`, mobile and web `npm run check`

Limits: the set is small and written by the team, so it shows behaviour, not real-world accuracy. It covers report analysis only; route advice has no single-agent comparison yet.

## 7. Not built or placeholder

- Voice input in the mobile app (a demo that records nothing)
- SOS alert dispatch and nearby police lookup
- AI follow-up questions after submission (the app asks only for missing time or street lighting before submission)
- Matching duplicates by meaning across languages
- Comparison of route advice against a single agent
- Officer account provisioning screens
- Fluent review of Sinhala and Tamil text

## 8. Risks and ethics

| Risk | Handling |
|---|---|
| A quiet area is read as safe | The app says no reports does not mean safe; never uses "safe" |
| False or malicious reports | Duplicate and spam flags, 3-report minimum, officer review of serious cases |
| A genuine report wrongly flagged | Known limit: flagged reports stay off the map |
| Under-rated severity | Critic and revision; serious red flags always reach an officer |
| Most reports are not human-reviewed | Stated plainly: accepted does not mean verified |
| Report text reaches a model provider | Redacted first; Zero Data Retention not yet confirmed, so use fictional data |
| Bias from who reports | Counts reflect reporting as well as risk |

## References

1. WHO, [Violence against women](https://www.who.int/news-room/fact-sheets/detail/violence-against-women) (2023 estimates, published 2025)
2. UN Women, [Facts and figures: Ending violence against women](https://www.unwomen.org/en/articles/facts-and-figures/facts-and-figures-ending-violence-against-women)
6. UNFPA Sri Lanka, [Sexual harassment on public buses and trains](https://srilanka.unfpa.org/publications/sexual-harassment-public-buses-and-trains)
7. UNFPA, [Ninety per cent of Sri Lankan women endure sexual harassment on public transport](https://aa.unfpa.org/news/ninety-cent-sri-lankan-women-endure-sexual-harassment-public-transport-unfpa-study-shows)

Reference numbers follow the team's [proposal](Proposal.docx).
