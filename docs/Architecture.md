# SafeStep architecture diagrams

These show the code as of 4 December 2026. Longer descriptions: [backend architecture](../project/ARCHITECTURE.md) and [journeys, hotspots and sharing](../project/docs/journeys-and-hotspots.md).

## System

One FastAPI application; slow model work happens after the response.

```mermaid
flowchart TB
  subgraph clients[Clients]
    M[Mobile app<br/>Expo and React Native]
    W[Authority web console<br/>React and Vite]
    T[Tracking page<br/>emergency contact]
  end
  subgraph api[FastAPI modular monolith]
    J[journeys<br/>places, routes, live journey, sharing]
    H[hotspots<br/>DBSCAN, 3-report floor]
    R[reports<br/>redaction, translation, consent]
    A[authority<br/>cases, actions, map]
    S[SOS and contacts]
    C[core<br/>auth, roles, country config, logging]
  end
  subgraph jobs[Background work, after the response]
    IA[Report analysis job]
    IL[Integrity checks loop]
    RG[Route advice graph]
    HJ[Hotspot refresh and purge loops]
  end
  DB[(Supabase<br/>Postgres, auth, RLS)]
  G[Groq<br/>gpt-oss-20b, whisper-large-v3]
  O[OSRM<br/>own server or public]
  P[Photon places<br/>Geoapify backup]
  M --> api
  W --> api
  T --> J
  R --> IA
  R -. queued in the database .-> IL
  J --> RG
  H --- HJ
  api --> DB
  jobs --> DB
  R --> G
  IA --> G
  RG -. opt-in .-> G
  J --> O
  J --> P
  H --> P
```

Image for slides: [system.png](diagrams/system.png)

## Report flow

Report analysis and the integrity checks are separate jobs. The orchestration is ordinary code, not a LangGraph graph. Tap details added after submission run the analysis again (needs migration 017): a re-run never lowers severity, drops a red flag or closes a case, and if it fails the earlier result is kept.

```mermaid
flowchart TB
  IN[Report text and location] --> CO[Coarsen location to about 1 km<br/>code]
  CO --> RE[Redact identifiers<br/>regex, then name and address model, then recheck]
  RE --> TR[Detect language and translate]
  TR --> CX[Extract time and street lighting<br/>ask the traveller if missing]
  CX --> SAVE[(Traveller confirms: report saved)]
  SAVE --> CL
  SAVE -. later .-> TAP[Traveller adds tap details<br/>lighting, crowd, setting, transport]
  TAP -. "analysis runs again, at most twice" .-> CL
  SAVE --> IN2[Integrity checks<br/>duplicates, spam, missing details]
  subgraph analysis[Incident analysis job, ordered in code]
    CL[Classifier] --> SA[Severity assessor<br/>extra parallel samples when unsure]
    SA --> CR[Severity critic]
    CR -- challenge with grounds, once --> RV[Severity reviser]
    RV --> CHK[Revision check<br/>code]
    CHK -- accepted --> CR2[Critic re-review]
  end
  CR -- agrees, or challenge without grounds --> ESC
  CHK -- rejected: first severity stays --> ESC
  CR2 -- revision stays unless challenged with grounds --> ESC[Escalation rules<br/>code]
  ESC -- high severity, serious red flag or failed analysis --> CASE[Officer case]
  IN2 -- flagged --> OFF[Left off the map]
  CASE --> DEC[Officer decision with reason<br/>logged]
  ESC -- otherwise, if not flagged --> MAP[DBSCAN hotspots<br/>3 reports or more]
  DEC -- confirmed --> MAP
```

Image for slides: [report-flow.png](diagrams/report-flow.png)

## Route flow

This is the LangGraph state graph. Route Risk and Integrity have different tools, and the audit can reject a draft.

```mermaid
flowchart TB
  REQ[From, to, mode, time of day, extra time] --> TOOLS[OSRM routes and exposure scores<br/>code]
  REQ --> EV[Integrity: how much evidence is there]
  TOOLS --> JOIN[Case record]
  EV --> JOIN
  JOIN --> D[Route Risk drafts advice<br/>may pick only an allowed route]
  D --> AU[Integrity audits the draft<br/>rules, then optional model check]
  AU -- passes --> OK[Show the advice]
  AU -- rejected --> REV[Route Risk revises once]
  AU -- audit unavailable --> TPL[Fixed template from tool output]
  REV --> RA[Integrity audits again]
  RA -- passes --> OK
  RA -- rejected --> TPL
```

Image for slides: [route-flow.png](diagrams/route-flow.png)

## Not built yet

Voice recording in the mobile app, AI follow-up questions after submission, cross-language duplicate matching, SOS alert dispatch and nearby police lookup. See [Changes from the proposal](../README.md#changes-from-the-proposal).
