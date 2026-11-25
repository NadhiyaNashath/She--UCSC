# Web frontend migration

The landing page was migrated from the standalone `frontend-web` repository
(https://github.com/GitReset-SafeAI/frontend-web, React + Vite) on 2026-11-25.

- **Copied:** the landing and not-found pages, the design tokens and fonts (`src/styles/index.css`,
  `design.md`), the shared components they use, the language switcher and the i18n setup, and the logo assets.
- **Changed:** the app shell is reduced to a header (logo, language switcher, log in) and a footer; the
  landing page's traveller buttons were removed (the header's "Log in" is the only entry point); the i18n bundles are cut down to
  the `common`, `web` and `account` (nav only) namespaces.
- **Left behind:** everything traveller-facing (reporting, safety map, emergency/SOS, account and contacts,
  Supabase and API clients, mocks).
- Earlier per-commit history is not included. The code was written by the contributors to that repository
  (Anuki Wanniarachchi, J.S.A. Abeytunge, Nadhiya Nashath, Ravindi Fernando).
- This is pre-existing code from before 16 November 2026: disclose it in `docs/PROJECT_DETAILS.md` as
  required by the competition rules.
