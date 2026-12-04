# Routes, journeys and hotspots: slides and likely questions

## Slide 1: From reports to a route suggestion

- Only accepted reports reach the map, grouped by DBSCAN. No area is shown with fewer than 3 reports.
- OSRM gives walking and driving routes. Plain code scores each one against the reported areas for the chosen time of day.
- Plain code decides which routes may be suggested. The model can never pick outside that set.
- SafeStep never calls a route safe.

## Slide 2: Two agents that check each other

- Integrity judges how much evidence there is, in parallel with routing.
- Route Risk looks into the routes with its own tools, picks an allowed one and writes the advice.
- Integrity audits the advice. A rejection says why, and Route Risk gets one revision.
- If it still fails, or the audit cannot be reached, the app shows fixed text built from the route data.
- Diagram: [route-flow.png](../diagrams/route-flow.png)

## Slide 3: Live journey and sharing

- The traveller shares a private link only while she chooses to. It expires.
- Only a hash of the link is stored, and only the latest position, never a track.
- Stopping deletes the journey, the link and the position.
- Checked against the real database on 4 December 2026: 25 of 25 checks passed.

## Slide 4: Limits we state

- Hotspots show where incidents were reported, not where danger is. A blank area is not a safe area.
- Our test hotspot data is synthetic.
- No router we use knows about traffic. Live location is sent only while the app is open.
- Sinhala and Tamil route wording still needs fluent review.
- Route benchmark results: **to be added after the full run.**

## Likely questions

**Why two agents for routes and not one prompt?**
The writer and the checker have different inputs and tools, and the checker can reject. A single prompt would be judging its own wording. Whether this scores better than one call is what the route benchmark measures; we will quote its numbers and not claim more than they show.

**What happens when the model is down?**
Routes, scores and the suggestion come from code, so they still work. The advice becomes fixed text from the route data, and the app says the AI was unavailable. If the audit itself cannot be reached, we go straight to that text.

**Can the model send someone down a worse route?**
No. Code marks which routes are allowed: those passing the fewest reported areas. A pick outside that set is rejected.

**What if no one has reported anything on a route?**
It is labelled "No reports on it", no model is asked, and the app says that this does not mean there is no risk.

**How is a traveller's location protected?**
Planning sends no identity. The route agents see counts and categories, no coordinates. Sharing is opt-in, expires, keeps one position and is deleted when stopped.

**Could someone fake reports to steer routes?**
An area needs at least 3 reports, flagged duplicates and spam are left off, and reports under review do not count. Duplicate matching is still limited to the same text, and we say so.

**Why Photon and not Nominatim?**
The public Nominatim service does not permit search-as-you-type. Photon uses the same OpenStreetMap data.

**What is still not built?**
Voice recording in the app, AI follow-up questions, cross-language duplicates, SOS alert dispatch and nearby police lookup.
