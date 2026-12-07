# Contributions

## Team Members

1. Nadhiya Nashath
2. Ravindi Fernando
3. Sathya Abeytunge
4. Anuki Wanniarachchi

---

## 1. Nadhiya Nashath

**Name:** Nadhiya Nashath  
**Area:** Incident reporting, report analysis agents and evaluation

**Features developed:**
- Set up the SafeStep repository, backend and agent architecture
- Built the authentication API
- Built the incident reporting API and the mobile reporting screens (location picker, automatic location, guidance screen)
- Built the report analysis agents and their orchestration, including agentic follow-up questions
- Added garbage-report detection and duplicate matching
- Built the legal advice lookup for survivors
- Sent failed analyses to a human reviewer
- Ran the evaluations (single vs multi-agent, human evaluation) and benchmarks
- Wrote the project documentation, proposal and gap analysis, and made the demo video

---

## 2. Ravindi Fernando

**Name:** Ravindi Fernando  
**Area:** Journey planner, routes and the Safety Map

**Features developed:**
- Moved the mobile app into the monorepo
- Built the journey planner with route comparison and extra-time choices
- Built the Route Risk agent: route tools, route advice and Integrity audit of the advice
- Built live journey sharing with emergency contacts and arrival confirmation
- Built emergency contacts management (edit, remove, set primary)
- Redesigned the Safety Map tab and built the reported-area (hotspot) map
- Set up our own walking and driving routing servers, with a backup place search
- Ran the route evaluations
- Wrote the project details, architecture diagrams and READMEs, and fixed SonarQube issues

---

## 3. Sathya Abeytunge

**Name:** Sathya Abeytunge  
**Area:** Report integrity, SOS and safety features

**Features developed:**
- Built the Report Integrity agent: spam, duplicate, identifying-details and missing-information checks
- Built the local redaction and recheck tool for reports
- Built the integrity decision layer and integrity status in report history
- Built the report history and recurring incidents features
- Built the SOS call feature (including direct dialling to Police 119) and SMS location sharing
- Built the emergency contacts API
- Added Sinhala and Tamil translation handling
- Ran the human ratings of route advice (blind A/B comparison and scoring)

---

## 4. Anuki Wanniarachchi

**Name:** Anuki Wanniarachchi  
**Area:** Officer web console and live agent pipeline

**Features developed:**
- Built the officer web console (web frontend) with the landing page and officer login
- Built the authority API and the console data source (live and mock modes)
- Built the hotspot map with case pinning in the console
- Built the live report pipeline that runs the report agents as a graph
- Added storing and viewing of report agent traces (trace viewer script)
- Added approach warnings before reported areas in the journey planner
- Added Tamil translations for the account and console features
- Wrote the CLAIMS documentation

---

## Gaps Addressed (7 Dec 2026)

The four gaps are listed in [GAPS_ANALYSIS.md](GAPS_ANALYSIS.md).

| # | Gap | Addressed by | What was done |
|---|-----|--------------|---------------|
| 1 | Anyone can sign in, genuine or not | **Nadhiya Nashath** | Email confirmation at sign-up: new accounts must enter a code sent to their email before they can log in |
| 2 | Recurring incidents are not linked or escalated | **Sathya Abeytunge** | Recurring incidents feature: repeated reports in an area are grouped into one officer review case, with a Patterns page in the officer console and warnings on the mobile Safety Map |
| 3 | No warning before reaching a vulnerable area | **Anuki Wanniarachchi** | Approach warnings: the journey planner warns the user before they reach a reported area on or near their route |
| 4 | Every available route is vulnerable | **Ravindi Fernando** | Support when every route passes reported areas: a quieter time of day to travel, police stations along the route, an overdue alert and a more prominent share-journey option |
