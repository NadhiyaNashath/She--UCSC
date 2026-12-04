# SonarQube findings still open, by owner

Local scan on 4 December 2026 (SonarQube Community, JavaScript and TypeScript included), after the fixes on `feature/journeys-hotspots`: quality gate OK, **security A**, **reliability D**, maintainability A, 0.6% duplication. The graded run reported security D and reliability C, so its rules or version differ from this scan.

Reliability is D because of one critical bug; fixing all seven bugs below should bring it to A.

## Anuki

| File:line | Rule | Fix |
| --- | --- | --- |
| project/scripts/test_authority_console.mjs:92 | javascript:S2871 (critical bug) | Give `sort()` a compare function |
| project/scripts/test_authority_console.mjs:97, 99 | javascript:S1244 (3 bugs) | Compare decimals with a tolerance |
| webfrontend/src/config/env.ts:15 | typescript:S8786 | Trim trailing slashes without a backtracking regex |
| webfrontend/src/features/account/LoginPage.tsx:10 | typescript:S8786 | Use `/^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/` |
| webfrontend/src/features/authority/pages/ActionLogPage.tsx:57 | typescript:S6843 | Remove the role from the table cell |

## Sathya

| File:line | Rule | Fix |
| --- | --- | --- |
| project/scripts/test_emergency_location_shares.mjs:46, 52 | javascript:S1244 (2 bugs) | Compare decimals with a tolerance |
| frontend/src/features/emergency/hooks/useEmergencyLocation.ts:105 | typescript:S8786 | Trim trailing slashes without a backtracking regex |
| frontend/src/features/reporting/reportRepetition.ts:12 | typescript:S8786 | Trim punctuation without a backtracking regex |

## Nadhiya

| File:line | Rule | Fix |
| --- | --- | --- |
| frontend/src/features/reporting/screens/ReportGuidanceScreen.tsx:60 | typescript:S9383 (bug) | Handle the promise's rejection |
| frontend/src/config/env.ts:5 | typescript:S8786 | Trim trailing slashes without a backtracking regex |
| frontend/src/services/api/client.ts:22 | typescript:S8786 | Same |

## Also found: mobile checks fail on main

`npm run check` in `frontend/` fails on commit 53ec579 before any of these changes:

- 33 tests in `reportConfirmation`, `reportConsent`, `reportFlow`, `reportReview` and the reporting translations parity test (`localeParity`).
- 10 lint errors in `DistrictPicker.tsx`, `useSubmitReport.ts`, `ReportConsentScreen.tsx` and four report test files.
- `account.test.tsx` is flaky: it passed and failed between runs of the same code.
