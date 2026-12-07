# SafeStep: Gap Analysis and Plans

This document checks four reported gaps against the current code (backend in `project/app`, mobile app in `frontend/src`, `incident` branch). For each gap it gives:

1. **What exists in code**, with file references.
2. **Review of the team notes**: which statements hold, which need correcting, and what they leave out.
3. **What's missing** and a **verdict**.
4. **Plan**: the fixes, in order, merging the team's suggestions with the code review.

## Summary

| # | Gap | Verdict | Main reason |
|---|-----|---------|-------------|
| 1 | Anyone can sign in, genuine or not | **Real** | The NIC is checked for format only, emails are auto-confirmed, and areas count reports, not different people |
| 2 | Recurring incidents are not linked or escalated | **Real** | Duplicates are flagged, never linked, and then removed from the map. One report = one case. No evidence uploads, no warnings |
| 3 | No warning before reaching a vulnerable area | **Partly real** → **built, app open only** | A banner appeared only once she was already *inside* an area. Now warned ahead; see [Gap 3 status](#status-7-dec) |
| 4 | Every available route is vulnerable | **Addressed** (branch `feature/gap4-exposed-routes`) | Honest least-exposure advice and detours, plus an every-route-exposed card (folded, opens to a quieter time), police stations on the map and a server-side overdue alert |

### Recommended for the finals (cheap, high impact)

| Priority | Fix | Gap | Effort |
|---|---|---|---|
| 1 | Areas need **3 different reporters**, not 3 reports | 1 | Small: one view and one clustering change |
| 2 | **Approach alert** 200–300 m before an area on the route | 3 | Small: phone only, no backend change. **Built** |
| 3 | **Every-route-exposed card**: a better time (sharing and approach alerts come during the journey) | 4 | ✅ Built |
| 4 | **Recurring label** on hotspot cards | 2 | Small–medium |
| 5 | Stop removing duplicates **from different reporters** from the map | 2 | Small |
| 6 | **Overdue alert** when she hasn't arrived by the expected time | 4 | ✅ Built (server side) |
| 7 | Real email confirmation, then **phone OTP** | 1 | Medium: SMS provider cost |

Larger, post-finals work:
- recurring-pattern cases for officers;
- evidence uploads;
- background and lock-screen alerts;
- device-integrity checks.

**Police stations along the route** (Gap 4) are now part of `feature/gap4-exposed-routes`: marked on the map and counted on each route card.

---

## Gap 1: Anyone can sign in, genuine or not

**Requirement:** The system must allow access only to genuine users.

### What exists in code
- **NIC check, format only.**
  - Accepts only female Sri Lankan NIC numbers by format ([nic.py:35-50](project/app/core/nic.py#L35-L50)).
  - The file states [nic.py:1](project/app/core/nic.py#L1): *"Basic NIC format eligibility only: this does not prove identity."*
- **One account per NIC,** with only an HMAC hash stored ([002_nic_registry.sql](project/app/db/migrations/002_nic_registry.sql)).
- **Sign-up limit:** 5 an hour **per IP address** ([config.py:48](project/app/core/config.py#L48)).
- **Report limits per account:** 10 an hour and 30 a day ([config.py:119-122](project/app/core/config.py#L119-L122), [021_report_rate_limits.sql](project/app/db/migrations/021_report_rate_limits.sql)).
- **Duplicate and spam checks** run on every report.
- **What the map leaves out:** flagged reports, reports still under review, and reports whose analysis isn't finished ([hotspots/repository.py:95-121](project/app/modules/hotspots/repository.py#L95-L121)).
- **Minimum size:** fewer than 3 reports never form an area ([shared/schemas/hotspots.py:28](project/app/shared/schemas/hotspots.py#L28)).

### Review of the team notes
| Statement in the notes | Check |
|---|---|
| NIC format and woman's NIC, one account per NIC, hash only, "does not prove identity" | ✅ Correct |
| "Sign-up attempts are rate-limited" | ⚠️ Correct but weak: the limit is **per IP address**, using `request.client.host`. Changing network, mobile data or a VPN bypasses it |
| Reports limited per user, per hour and per day (migration 021) | ⚠️ Correct, but the limiter **fails open**: if it errors, the report goes through ([reports/router.py:71-87](project/app/modules/reports/router.py#L71-L87)) |
| Map ignores flagged and under-review reports; fewer than 3 never form an area | ✅ Correct |
| "Check whether the eligibility view already does [different reporters]" | ❌ **It does not.** `hotspot_eligible_reports` ([004_reporting_tables.sql:372-377](project/app/db/migrations/004_reporting_tables.sql#L372-L377)) has no reporter column, and clustering counts reports. **One account can make an area alone** with 3 differently-worded reports, well within its 10/hour limit |
| *Not mentioned* | ❌ **Email is never confirmed**, and every account is stamped verified. [auth/service.py:85-86](project/app/modules/auth/service.py#L85-L86) sets `"email_confirm": True` and `"nic_verified": True` without any check. Accounts can be made with fake emails |
| Honest line for the judges | ✅ Good framing. Say "NIC **format** checks", not "NIC checks", so it doesn't sound like identity is verified |

### What's missing
- No real identity proof: no phone check, no email confirmation, no registry lookup.
- Hotspots do not need different reporters.
- No trust level, no suspension, no device checks.
- Report limits fail open.

### Verdict: **Real**
Faking is made more expensive, but one person with one account can still create a public hotspot.

### Plan
1. **Areas need different reporters** *(do first; cheapest, highest impact)*
   - New migration replacing `hotspot_eligible_reports`. Add `reporter_key = HMAC(secret, owner_id)`, joined through `report_owners`, so no user ID leaves the database.
   - [clustering.py](project/app/modules/hotspots/clustering.py) and [hotspots/repository.py](project/app/modules/hotspots/repository.py): an area must have **at least 3 distinct `reporter_key`s**. Each reporter counts once per area, so one account's 5 reports count as 1.
   - Test: 3 reports from one account → no area. 3 reports from 3 accounts → an area.
2. **Real email confirmation.** ✅ **Done.**
   - Accounts are created unconfirmed and Supabase emails a code, which the app asks for after signup or at a later login.
   - Setup steps: [project/docs/email-confirmation.md](project/docs/email-confirmation.md).
   - Still to do: stop stamping `nic_verified: True`; rename it `nic_format_ok` or set it to false.
3. **Phone OTP** (team suggestion; agreed). Use Supabase Auth phone sign-in with an SMS provider, and allow one account per verified phone. Store a hash of the phone number for duplicate checks, like the NIC. Add the step to [AuthScreen.tsx](frontend/src/features/account/screens/AuthScreen.tsx) and [supabaseAuth.ts](frontend/src/services/auth/supabaseAuth.ts).
4. **New accounts count for less** (team suggestion; agreed).
   - Add `profiles.trust_level` (`new` → `established` → `trusted`):
     - `established` after N days, or after the phone is verified;
     - `trusted` once an officer confirms one of the user's reports.
   - In clustering, weight reports by trust (e.g. new 0.5, established 1, trusted 1.5). An area still needs 3 distinct reporters.
5. **Suspension.** Add `profiles.suspended_at`, an officer `suspend`/`unsuspend` action in [modules/authority](project/app/modules/authority/), and a 403 in `require_role` ([core/auth.py](project/app/core/auth.py)). Reports from suspended users drop out of hotspots.
6. **Fail closed.** If the report limiter is down, allow 1 report per hour per account instead of unlimited.
7. **Device checks** (team suggestion; later). Apple App Attest and Google Play Integrity block scripts and emulators. They need a native module (a custom dev client, not Expo Go) and a backend step to check the result. They also affect the emulator-based demo, so add them after the finals.

---

## Gap 2: Recurring incidents aren't linked or escalated

**Requirement:** Recurring incidents involving the same person or situation must reach the police with their evidence, and other users must be made aware of them.

### What exists in code
- **Duplicate detection across users:**
  - same or ≥80% similar text;
  - same ~1 km cell or district;
  - within 24 hours ([integrity/duplicates.py:15-16,141-201](project/app/agents/integrity/duplicates.py#L15-L16)).
- **Hotspots** cluster reports **by place**. Each area then shows top incident types, the peak time of day and how recent the reports are ([clustering.py:154-227](project/app/modules/hotspots/clustering.py#L154-L227)).
- **Officer console:** escalated cases (`/cases`) and published areas (`/authority/hotspots`) ([authority/router.py:69-107](project/app/modules/authority/router.py#L69-L107)).
- **Red flag:** the AI can set a `repeated_offender` flag, based on one report's own text ([incident_analysis/schemas.py:38](project/app/agents/incident_analysis/schemas.py#L38)).

### Review of the team notes
| Statement in the notes | Check |
|---|---|
| "The duplicate check links near-identical reports" | ❌ It **flags** them; it does not link or merge (*"flag only, never reject, remove or merge"*). Worse, flagged reports are **removed from hotspots** ([hotspots/repository.py:120](project/app/modules/hotspots/repository.py#L120)). When two women report the same man in similar words, the map gets **weaker**, not stronger |
| "Hotspots group repeat reports by place, type and time of day" | ⚠️ They group **by place only**. Type and time of day are **summary labels** on the area, not grouping keys. Five different incident types in one place form one area |
| Officer console shows escalated cases and published areas | ✅ Correct |
| "Escalation is still decided per report, so only partly covered" | ⚠️ Escalation per report is correct: one report = one case (`report_id ... unique`, [006_incident_analysis.sql:32](project/app/db/migrations/006_incident_analysis.sql#L32)), and repetition is not an escalation reason ([authority/schemas.py:21-23](project/app/modules/authority/schemas.py#L21-L23)). But the requirement's three parts (linked case, evidence to police, warning users) are all missing, so **the gap is real**. Only general area risk exists |
| "Sent to the police with all their evidence" | ❌ **No evidence uploads exist** (no photo or file picker, no storage bucket). Audio is used only for speech-to-text. Nothing is pushed to police; the console is a pull-only queue. Both must be built before this promise holds |
| Same person: optional description, officer-only, system flags "possibly related", **officer decides** | ✅ **Better than an automatic link.** It avoids false accusations from AI matching. Adopted below |
| Never show anything that describes a person to users | ✅ Agreed |

### What's missing
- No link between reports about the same situation or person.
- No grouped case for officers.
- No evidence attachments.
- No "recurring" signal for users.
- Duplicates from different reporters reduce map evidence instead of adding to it.

### Verdict: **Real**
Only area-level risk exists. That is general awareness, not recurring-incident handling.

### Plan
1. **Count duplicates from different reporters as backing, not spam** *(small, do first)*
   - In [hotspots/repository.py](project/app/modules/hotspots/repository.py), exclude a `possible_duplicate` report only when it comes from the **same** `reporter_key` (see Gap 1).
   - Similar reports from **different** reporters count, once per reporter.
2. **Recurring-pattern detection: same situation** (team suggestion)
   - New `project/app/agents/integrity/linking.py`, run after each analysis. It groups reports with:
     - the same hotspot area or grid cell;
     - the same incident type;
     - the same time-of-day period;
     - reports within 14 days;
     - **3 or more distinct reporters**, so one person can't fake a pattern (ties to Gap 1).
   - Store the groups in `incident_patterns(id, area, category, time_period, first_at, last_at, reporter_count)` and `incident_pattern_reports`.
3. **Same person: officer decides** (team approach)
   - Add an optional follow-up, *"Can you describe the person or vehicle?"*, in [followup_questions.py](project/app/agents/incident_analysis/followup_questions.py). It uses structured fields: vehicle type and colour, approximate age band, clothing or uniform, and the plate if seen.
   - Store these **on the officer side only**, in a new table not covered by the public views. Only reporters who consented are shown.
   - The system shows "**possibly related**" between reports when structured fields match. For plates, match on a normalised HMAC of the plate, never the raw text.
   - **The system never links people on its own.** The officer clicks *Link* or *Not related*.
4. **One case for officers**
   - Add a `recurring_pattern` escalation reason ([authority/schemas.py](project/app/modules/authority/schemas.py)).
   - When a pattern forms, open **one** pattern case (or update the existing one) listing all linked reports.
   - Console: a timeline of linked reports, with *link* and *unlink* actions ([modules/authority](project/app/modules/authority/), [015_authority_console.sql](project/app/db/migrations/015_authority_console.sql)).
5. **Evidence and the police hand-off**
   - Attachments:
     - a private Supabase Storage bucket and a `report_attachments` table;
     - a photo or audio picker in [ReportDetailsScreen.tsx](frontend/src/features/reporting/screens/ReportDetailsScreen.tsx), with EXIF location stripped before upload;
     - officers see attachments through short-lived signed URLs, **only with the reporter's consent**.
   - **"Export for police"**:
     - one bundle (PDF or JSON) per pattern case: summaries, times, area, consented attachments and reporter contacts;
     - who exported it and when is recorded.
   - Be honest about the hand-off: the officer console *is* the police channel. Nothing is sent automatically.
6. **Warning other users** (team suggestion)
   - Add `recurring` to the hotspot response: category, count, period, last date.
   - Show a label in [HotspotDetailCard.tsx](frontend/src/features/safety/components/HotspotDetailCard.tsx), for example: *"Recurring: 4 reports of being followed here in the last 2 weeks, mostly in the evening."*
   - Route advice ([reasoning.py](project/app/modules/journeys/reasoning.py), [route_risk/prompts.py](project/app/agents/route_risk/prompts.py)) can mention a recurring pattern on a route.
   - The approach alert (Gap 3) can use the same text.
   - **No description of any person, ever**, in user-facing output.
7. **How to check it works**
   - 3 accounts report "being followed" in one area in the evening within 14 days → one pattern, one case, and the hotspot card shows the label.
   - The same reports from one account → no pattern.
   - No public API response contains description fields.

---

## Gap 3: No warning before reaching a vulnerable area

**Requirement:** Users must not unknowingly enter a vulnerable area.

### What exists in code
- **Areas shown:** the map and each route card list the areas a route passes.
- **Live journey:** follows her GPS every 3 s or 3 m along the chosen route ([useLiveJourney.ts:228-232](frontend/src/features/safety/hooks/useLiveJourney.ts#L228-L232)).
- **Inside-area check:** an "inside an area" test ([useLiveJourney.ts:528](frontend/src/features/safety/hooks/useLiveJourney.ts#L528)) shows a banner, *"You are in a reported area"* ([JourneyPanel.tsx:205-218](frontend/src/features/safety/components/JourneyPanel.tsx#L205-L218)).
- **Foreground only:** background location is off ([app.config.ts:39-40](frontend/app.config.ts#L39-L40)), and `expo-task-manager` and `expo-notifications` are not installed.

### Review of the team notes
| Statement in the notes | Check |
|---|---|
| Areas on map, route cards list areas, live journey follows her | ✅ Correct |
| "There's no warning while she travels" | ⚠️ Not quite: there **is** a banner, but only **once she's already inside** an area, with no vibration. The gap is that nothing warns her *before* |
| Approach alert 200–300 m before, phone only, no backend change | ✅ Correct and cheap. The app already holds the route and the hotspots ([useHotspots.ts](frontend/src/features/safety/hooks/useHotspots.ts)), so nothing new is sent to the server. **Improvement:** 200–300 m suits walking. For driving, use **time** (about 30–45 s ahead), or she'll be inside before reading it |
| "Left your route" warning | ✅ Good idea. It **doesn't exist yet**: no off-route detection in the code |
| Only works with the app open; background needs extra permission and battery | ✅ Correct and honest. Sharing already keeps the screen awake during a journey |

### What's missing
- No look-ahead warning, and no vibration on approach.
- No off-route detection.
- No background or lock-screen alerts.
- Nothing outside a planned journey.

### Verdict: **Partly real**
She is told once she's inside an area, not before.

### Status (7 Dec)
Built on branch `feature/approach-warnings` ([approach.ts](frontend/src/features/safety/utils/approach.ts), [useApproachWarnings.ts](frontend/src/features/safety/hooks/useApproachWarnings.ts)). Details in [journeys and hotspots](project/docs/journeys-and-hotspots.md#4-live-journey-and-sharing).
- **Plan 1, approach alert: built**, with these differences:
  - look-ahead is a distance by mode, 300 m walking and 1 km driving (about 70 s at 50 km/h), not speed × 40 s;
  - the banner names the area and the distance, but not its categories or peak time;
  - actions are Find another way, Share my trip and OK; no Call my contact.
- **Plan 3, areas off the route: built.** More than 60 m off the line, the check uses her direction of travel against all nearby areas.
- **Plan 4, partly:** **Watch around me** on the map follows her with no route, by direction of travel. It is foreground only, not a background setting.
- **Not built:** the "left your route" alert (plan 2) and background or lock-screen alerts (plan 4). The screen is kept awake for the whole journey instead.
- **Plan 5, checks: done.** Unit tests in [approach.test.ts](frontend/src/test/approach.test.ts) and screen tests in [liveJourney.test.tsx](frontend/src/test/liveJourney.test.tsx). Simulator demo: [demo-approach.sh](frontend/scripts/demo-approach.sh).

### Plan
1. **Approach alert** (team suggestion; finals feature)
   - New helper `frontend/src/features/safety/utils/nextAreaAhead.ts`:
     - **input:** current position, route line, hotspot areas;
     - **output:** the first area the route enters *ahead* of her, and the distance along the route to its edge.
   - In [useLiveJourney.ts](frontend/src/features/safety/hooks/useLiveJourney.ts), expose `areaAhead`. Fire when:
     - **walking:** ≤ 250 m to the edge;
     - **driving:** ≤ max(300 m, speed × 40 s).
   - **Once per area per journey.** Don't re-fire if GPS jitters around the threshold; wait until she's 100 m further out before re-arming.
   - **Vibration:** use a pattern distinct from the arrival buzz.
   - **Banner** in [JourneyPanel.tsx](frontend/src/features/safety/components/JourneyPanel.tsx), using the area's real data: *"In about 250 m you'll pass an area where being followed was reported, mostly in the evening."* If Gap 2 is built, add the recurring label. Keep the existing caveat (*"not a warning about now"*).
   - **Banner actions:**
     - **Way round:** compare routes again from her current position.
     - **Share journey:** reuse the existing sharing.
     - **Call my contact:** reuse [useEmergencyCall.ts](frontend/src/features/emergency/hooks/useEmergencyCall.ts).
   - Strings in en, si and ta (`frontend/src/i18n/locales/*/safety.json`).
2. **"Left your route" alert** (team suggestion)
   - She is off route when she is **more than 60 m from the route line for over 20 s**, with GPS accuracy ≤ 30 m.
   - **Banner:** *"You've left your route"*, with **Re-route** and **Share**.
   - If off-route while sharing, show *"off route"* on the contact's tracking page ([tracking_page.py](project/app/modules/journeys/tracking_page.py)). This is a small backend field.
3. **Areas off the route.** Once off route, also run the approach check against *all* nearby areas, not just those on the route.
4. **Background and lock screen** (after the finals)
   - Add `expo-task-manager` and `expo-notifications`, and enable background location in [app.config.ts](frontend/app.config.ts) with honest permission text.
   - Register geofences (`Location.startGeofencingAsync`) for the nearest ~20 areas (the iOS limit), each with a +200 m buffer. Entering one sends a local notification.
   - An opt-in **"Watch my area"** setting in [AccountScreen.tsx](frontend/src/features/account/screens/AccountScreen.tsx) runs alerts without a planned journey.
5. **How to check it works**
   - Jest tests for `nextAreaAhead`:
     - area ahead;
     - area behind;
     - area near but off the route;
     - two areas in a row;
     - the re-arming rule.
   - Jest tests for off-route detection: the GPS-accuracy gate and the 20 s timer.
   - On the emulator, play back a simulated GPS route. The alert fires before the area edge, only once, and "left your route" fires after a detour.

---

## Gap 4: Every route is vulnerable

**Requirement:** The system must still support the user when every route to their destination is vulnerable.

### What exists in code
- **Detours:** if every route within her extra time passes an area, the backend asks for detours around up to 3 areas ([journeys-and-hotspots.md:39](project/docs/journeys-and-hotspots.md)).
- **Least exposure:** only routes passing the fewest avoidable areas may be suggested ([routing.py:646-658](project/app/modules/journeys/routing.py#L646-L658)).
- **What the agent weighs:** distance inside each area, report counts, how recent they are, and time of day ([route_risk/prompts.py:18-22](project/app/agents/route_risk/prompts.py#L18-L22)).
- **Honesty:**
  - it never claims a route avoids an area it passes;
  - every draft is **audited** by Integrity, with one revision allowed before a fixed fallback ([route_risk/agent.py:8-14](project/app/agents/route_risk/agent.py#L8-L14)).
- **Start and destination areas** are stated, not counted ([reasoning.py:155-160](project/app/modules/journeys/reasoning.py#L155-L160)).
- **What the UI says:** *"No route avoids every reported area"* ([RouteComparisonCard.tsx:72-83](frontend/src/features/safety/components/RouteComparisonCard.tsx#L72-L83)). The cost of a longer detour is shown ([TripOptions.tsx](frontend/src/features/safety/components/TripOptions.tsx)).
- **Time of day:** she can change it and compare again ([SafetyMapScreen.tsx](frontend/src/features/safety/screens/SafetyMapScreen.tsx)).
- **Arrival check:**
  - At the destination (within 30 m), the app buzzes and asks if she has arrived, then reminds her after 3 minutes ([useLiveJourney.ts:162-181](frontend/src/features/safety/hooks/useLiveJourney.ts#L162-L181)).
  - The contact's tracking page shows **"call"** if arrival isn't confirmed within 3 minutes ([journeys/service.py:53,484](project/app/modules/journeys/service.py#L484)).
  - Sharing ends after 60 minutes.

### Review of the team notes
| Statement in the notes | Check |
|---|---|
| Detours, fewest-areas rule, agent weighing, never says "avoids", audited | ✅ All correct |
| Start and destination areas stated, not counted; extra-time cost told | ✅ Correct |
| Suggest a different time using the time-of-day option | ✅ Good. Most of the work is done: the re-compare exists, and the peak periods already reach the agent ([routing.py:611-613](project/app/modules/journeys/routing.py#L611-L613)) |
| "Show police stations along the route (already built and parked)" | ✅ Built and phone-tested on 6 Dec, now included in `feature/gap4-exposed-routes`. It finds stations **along a route** (journeys module). It does **not** replace `nearby_police()` ([sos/service.py:132-133](project/app/modules/sos/service.py#L132-L133)): that SOS placeholder needs stations near her **current position**, a separate small job that can reuse the same data file |
| Check-in timer: "the arrival question with its reminder already does part" | ✅ Correct, with two holes: (1) it only starts when she **reaches the destination**, so if she never arrives, nothing alerts; (2) the contact is **not notified**, they must have the tracking page open to see "call" |

### What was missing (before 7 Dec)
- No separate "every route is exposed" result that changes behaviour.
- No suggestion of a better time.
- No prompt to share the journey.
- Police stations along the route were built but parked.
- No overdue alert when she never arrives.

### Verdict: **Addressed**
The core "least-exposed, honest" behaviour was already solid. The extra support for the worst case is now built on `feature/gap4-exposed-routes` (7 Dec).

### What was built

**1. `all_routes_exposed` flag** ([routing.py](project/app/modules/journeys/routing.py) `Comparison.all_exposed`, [journeys/schemas.py](project/app/modules/journeys/schemas.py) `RoutesResponse.all_routes_exposed`)
- True only when the fewest **avoidable** areas on any route she may be suggested is above 0, **and** no longer route avoiding them is shown, **and** none is held back for more extra time.
- Not set for areas only around her start or destination (every route crosses those), or when a clear route needs more extra time: those keep their own messages ("A longer route avoids them" and the hidden-route offer).

**2. A better time, from real counts** ([journeys/service.py](project/app/modules/journeys/service.py) `_reports_by_time`, `RouteOption.reports_by_time`)
- Only when every route is exposed, the backend reads the areas for each time of day (morning to late night) and counts the reports in the areas each shown route enters.
- If any time of day can't be read, no counts are sent: a partial picture could point to a time that only looks quieter.
- The app ([quieterTime.ts](frontend/src/features/safety/utils/quieterTime.ts)) names another time only when it has **at least 2 fewer reports** than the time chosen ("Fewer reports on this route in the morning: 2, against 9 at the time you chose"). With "Any time" it says when reports are most and fewest. Always followed by "Fewer reports does not mean no risk."
- One tap compares the routes again at that time.
- **Not given to the Route Risk agent.** Its advice is unchanged. Times would need adding to its tool output and to the audit's supported claims first, or every draft mentioning a time would be rejected.

**3. Every-route-exposed card** ([ExposedRouteSupport.tsx](frontend/src/features/safety/components/ExposedRouteSupport.tsx)), under the map, before the journey starts. It replaces the one-line "No route avoids every reported area" notice in the route list, so this is said once.
- **A better time** (above), when the counts clearly differ.
- **Folded by default:** the card shows one line with a red alert icon and opens on a tap to the description, the quieter time and a button to compare the routes again for it.
- **Sharing:** not repeated on the card. The existing share bar on the journey card was made more prominent (a filled navy bar) so she finds it as soon as the journey starts.
- **Police stations** within 300 m of the chosen route are marked on the map and counted on each route card, so the card doesn't repeat them.

**4. Overdue alert** ([journeys/service.py](project/app/modules/journeys/service.py) `overdue_at`, [tracking_page.py](project/app/modules/journeys/tracking_page.py))
- **Overdue** = still travelling (not arrived) past the expected time **plus half of it, and at least 15 minutes more**. Generous, because walking times can be estimates.
- **Worked out on the server**, not the phone: the contact's tracking page shows "They have not arrived by the expected time. If you are unsure, call them" even if her phone is dead or the app closed. `call_suggested` is set too.
- **Her app** hears it with the next position it sends and shows "You are later than expected, so your contact's page now suggests calling you."
- **Limits:**
  - only while she is sharing, since the journey is saved on the server only then;
  - counted from when sharing started, with the whole route's time, so it errs late, not early;
  - a link ends at the journey's time plus an hour (4 hours at most), so on very long journeys the link can end before "overdue";
  - the contact is told on the page, not by SMS. An automatic SMS needs a provider (cost): post-finals.
- **Changed from the earlier plan:** no SMS draft from her phone. If she is in trouble she can't press Send, so it wouldn't help when it matters.

**5. Already existed, so not built:** the SOS button is in the Safety Map header during a journey ([MainTabs.tsx](frontend/src/app/navigation/MainTabs.tsx) `SosPill`).

**Text** in English, Sinhala and Tamil ([safety.json](frontend/src/i18n/locales/en/safety.json) `exposed.*`, `journey.overdue`; [shared locales](project/app/shared/locales/en.json) `tracking_overdue`). The Sinhala and Tamil lines need a fluent check.

### How it was checked
- **Backend:** [test_gap4_exposed_routes.py](project/tests/test_gap4_exposed_routes.py), 14 tests:
  - when the flag is and isn't set (clear route, hidden route, areas only at the endpoints);
  - counts per time of day, and none when a time can't be read;
  - the routes endpoint end to end;
  - the overdue rule (25, 60 and 10-minute trips), the contact's page, her app, and no overdue after arrival;
  - the tracking page text in all three languages.
- **App:** [exposedRoutes.test.tsx](frontend/src/test/exposedRoutes.test.tsx), 8 tests: the contract, the quieter-time rule, the card replacing the notice, and one tap re-comparing at the quieter time.
- **Full runs** (before the card was simplified; its tests rerun after): backend 2,006 passed. App 573 passed; the 23 failures are the same ones already on `main` (account, report confirmation, locale parity), none from these changes.

---

## Cross-cutting notes
- **Privacy stays first.**
  - Users never see personal descriptions.
  - Plates are matched only as HMACs.
  - Officers see only what reporters consented to share.
  - The system suggests links; officers decide.
- **Shared foundations.**
  - The distinct-reporter count (Gap 1) is needed by Gap 2's patterns and the duplicate fix.
  - The approach alert (Gap 3) also covers Gap 4: on an exposed route she is warned before each area. It could feed Gap 2's recurring label.
- **Correct before the judges see it:**
  - "nic_verified" is set without any check;
  - "duplicates link reports" is not true either: they are flagged and dropped from the map.
- **Docs to update when these are built:** [docs/CLAIMS.md](docs/CLAIMS.md), [docs/PROJECT_DETAILS.md](docs/PROJECT_DETAILS.md), [project/docs/authority-api.md](project/docs/authority-api.md), [project/docs/journeys-and-hotspots.md](project/docs/journeys-and-hotspots.md).
