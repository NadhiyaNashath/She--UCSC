# SafeStep workflows

How a report, a review, the map and a journey move through the system, as built. For the design reasons see [PROJECT_DETAILS.md](PROJECT_DETAILS.md).

## System overview

```mermaid
flowchart LR
    M[Traveller mobile app] --> API[FastAPI backend]
    W[Authority web console] --> API
    C[Contact's browser<br/>tracking page] --> API
    API --> J[Background jobs]
    J --> A[Agents]
    A --> G[Groq models]
    API --> DB[(Supabase Postgres)]
    J --> DB
    API --> R[OSRM routing]
    API --> P[Photon place search]
```

Agents never run inside a user's request. They run as background jobs and write their results to the database.

## 1. Submitting a report

```mermaid
flowchart TD
    A[Traveller types a report] --> B[Pattern redaction<br/>phone, email, ID number]
    B --> C[Model finds names and addresses<br/>server removes them]
    C --> D[Language detection]
    D --> E[Translation to English if needed]
    E --> F[Context check: is the time or<br/>street lighting missing?]
    F --> G[Traveller reviews redacted text<br/>and English side by side]
    G --> H[Submit: report saved once]
    H --> I[Analysis job]
    H --> K[Duplicate and spam check]
```

- If name and address removal or translation fails, nothing is saved and the traveller is asked to try again.
- Only an approximate location (about 1 km) or a district is stored.
- The traveller chooses whether an officer may see their name and email, and can change that later, withdraw or delete the report.
- Voice input in the app is a demo: it records nothing.

## 2. Analysing a report (agents)

```mermaid
flowchart TD
    S[Redacted report] --> C[Classifier<br/>type, red flags, summary]
    C --> A[Severity Assessor<br/>seven evidence factors, severity, confidence]
    A -->|confidence below 0.65| SC[Three more assessments in parallel]
    A --> CR[Severity Critic]
    SC --> CR
    CR -->|agrees| F[Final severity]
    CR -->|disagrees| RV[Reviser: one revision]
    RV --> CR2[Critic reviews the revision<br/>verdict logged only]
    CR2 --> F
    F --> T[Optional support and legal lookups<br/>off by default]
    T --> D{Rules in code}
    D -->|high severity or serious red flag| H[Case for an officer]
    D -->|otherwise| OK[Stored, no case]
    C -.classifier or assessor fails.-> H
```

- Serious red flags: sexual violence, weapon, injury, threat to life, a child involved, danger right now.
- `garbage` (no incident content) is accepted only at 0.8 confidence or more; otherwise it is relabelled `unknown`.
- The critic and reviser are optional checks. If either cannot be reached, or replies with output that fails validation, the Severity Assessor's severity is kept and the reason code `critic_unavailable` is recorded. The analysis still completes.
- After a revision, the critic's second verdict is logged but does not change the result: the revised severity is used. If that second review fails, the revision is dropped and the first assessment is restored.
- If the classifier or the Severity Assessor fails, including one of the extra low-confidence assessments, the analysis fails and a case opens for an officer.
- The job is best effort: it is not a durable queue. A sweep job retries reports left waiting.

## 3. Duplicate and spam check

Runs separately for each new report, from a database queue (checked every 5 seconds, up to three attempts). It uses rules, not a model. It stores flags only, such as `possible_duplicate` or `possible_spam`, and never changes or rejects a report. Flagged reports are left off the map.

## 4. Officer review

```mermaid
flowchart LR
    Q[Case queue] --> D[Case detail<br/>AI summary, type, severity,<br/>red flags, approximate area]
    D --> X{Officer decides<br/>with a written reason}
    X --> C[Confirm]
    X --> DI[Dismiss]
    X --> MI[Request more information]
    C --> L[(Append-only action log)]
    DI --> L
    MI --> L
```

Officers act only in their own regions, never see the report text, and see the reporter's name and email only with current consent.

## 5. Building the map

```mermaid
flowchart TD
    R[Submitted reports with a 1 km location] --> E{Eligible?}
    E -->|analysis complete,<br/>no flag,<br/>no case or confirmed case| DB[DBSCAN clustering<br/>at least 3 reports]
    E -->|otherwise| N[Left out]
    DB --> W[Weigh by severity,<br/>confidence and age]
    W --> M[Areas of 500 m radius]
    M --> APP[Safety Map and officer map]
```

- `garbage` reports are left out unless a review confirmed them. District-only reports are never mapped.
- Areas are recalculated every 15 minutes, and within a minute of a report being withdrawn or deleted.

## 6. Planning a journey (agents)

```mermaid
sequenceDiagram
    participant App
    participant API
    participant IA as Integrity agent
    participant RR as Route Risk agent
    App->>API: start, destination, walk or drive, time of day, extra time
    API->>API: OSRM candidates, score against reported areas, rules pick allowed routes
    API-->>App: routes (shown at once)
    API->>IA: assess evidence around the journey
    API->>RR: route facts
    RR->>RR: inspect and compare routes (up to 3 tool calls)
    RR->>IA: draft advice and chosen route
    IA->>IA: rule checks, then optional model check
    IA-->>RR: rejected, with reasons
    RR->>IA: one revision
    IA-->>API: approved, or use the rule-written text
    App->>API: ask for the advice
    API-->>App: advice labelled AI estimate, or marked as from route data
```

- Only routes allowed by the rules (fewest avoidable reported areas) may be recommended.
- No model is used when there is only one route or nothing is reported on any route.
- Approved advice for the same rounded facts is reused for an hour.

## 7. Live journey and sharing

1. The traveller starts a journey. The position stays on the phone.
2. Before the route enters a reported area (about 300 m on foot, 1 km by car), the phone vibrates and says so, with the choice to find another way or share the journey. It vibrates again on entering. With no route planned, **Watch around me** does the same in the direction they are moving. This works only with the app open.
3. If they share, the server creates a private link (stored only as a hash) and opens an SMS draft to their first emergency contact, or the share sheet.
4. While sharing, the app sends the latest position at most every 10 seconds. No trail is kept.
5. The contact's page refreshes every 5 seconds and warns if no position arrives for 2 minutes.
6. Near the destination the traveller is asked to confirm arrival.
7. Stopping sharing or ending the journey deletes the link and position.

## 8. SOS

The traveller picks a saved contact, then calls with the phone's dialer or sends an SMS draft with a 30-minute location link. SafeStep does not place calls, send messages or alert the police by itself.

## What happens when something fails

| Failure | What the system does |
|---|---|
| Model busy or unreachable during report preparation | Nothing saved; the traveller retries |
| Report analysis fails (classifier or Severity Assessor) | Opens a case for an officer |
| Severity Critic or Reviser unreachable, or its reply fails validation | Keeps the Severity Assessor's severity, records a reason code, and completes the analysis |
| Route advice model fails or is rejected twice | Shows advice written from the route data, and says so |
| Own routing server off | Uses the public routing server |
| No routing server reachable | Shows approximate paths, and says so |
| Main place search unreachable | Uses the backup search if a key is set |
| Eligibility data cannot be read | The map shows an error rather than unchecked reports |
