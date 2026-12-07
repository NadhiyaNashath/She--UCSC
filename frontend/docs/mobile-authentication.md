# Mobile authentication

Authentication always uses Supabase, independently of `EXPO_PUBLIC_DATA_MODE`. There is no runtime demo account or guest entry. Signed-out users see only Auth; a successful login opens Home. Fake accounts and contacts live only in `src/test/fakes/`, injected by Jest. An import-boundary test prevents runtime imports of test-only code.

## Configuration

Copy `frontend/.env.example` to `frontend/.env` and fill in the required public settings. The template contains variable names only. Configure `EXPO_PUBLIC_SUPABASE_URL` and `EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY` for the same Supabase project as FastAPI, and `EXPO_PUBLIC_API_BASE_URL` with the device-reachable backend origin. Restart Metro after changes.

Use an HTTPS Supabase project origin and its public `sb_publishable_` key. Never bundle a secret/service-role key, `NIC_HASH_PEPPER`, passwords or user tokens. The SDK client is created lazily and rejects invalid configuration. The existing React Native URL implementation is used.

`EXPO_PUBLIC_API_PREFIX` is optional and defaults to empty. No `/api/v1` prefix is added automatically; configured deployment prefixes and explicit adapter paths are preserved. Leave the prefix empty for this backend. Existing feature adapters that explicitly use legacy paths must be checked against their own backend contracts; this auth change does not rewrite them.

## Signup and login

1. The form accepts an optional name, email, password, password confirmation and NIC. Name is trimmed, empty means absent, and nonempty names may contain up to 60 characters. Signup passwords require 8 to 72 characters with letters and numbers, and confirmation must match. NIC whitespace is removed and letters uppercased; the app checks only old/new number format. Eligibility and duplicate prevention belong to FastAPI.
2. `POST /auth/signup` sends `{name?, email, password, confirm_password, nic}` to FastAPI without a session token. The backend alone uses the Supabase admin API with public Supabase signup disabled. It creates the traveller role in `app_metadata`; the optional name is `user_metadata.display_name`. The response is `201 {id, email}` and does not establish a session.
3. Raw NICs are never stored, logged, traced, returned, placed in navigation/query caches, or sent to Supabase or a model. The backend stores only a keyed hash in its private duplicate-account registry, plus verification metadata. This format-based eligibility check does not prove identity. See the backend architecture for canonicalisation, registry isolation and pepper rules. Passwords and NICs remain only in transient form/request state and are cleared on mode changes, successful signup/login and form unmount.
4. After successful signup, the screen calls Supabase `signInWithPassword` directly with email and password. When email confirmation is on (the default, see `project/docs/email-confirmation.md`), the backend creates the account unconfirmed and Supabase emails a confirmation code. Login then fails with `email_not_confirmed`, and the screen shows a **Confirm your email** step:
   - The user enters the code. The app calls `verifyOtp({ email, token, type: 'email' })`, which confirms the account and returns a session.
   - **Send a new code** calls `resend({ type: 'signup', email })`. It is disabled for 60 seconds after each code is sent.
   - **Back to log in** returns to Login with the email kept.

   A user who signed up but never confirmed sees the same step on their next login. Wrong and expired codes share one fixed message. If login fails for any other reason, the screen returns to Login with email filled, sensitive fields cleared and a short account-ready notice. Ordinary login also goes directly to Supabase; the backend has no login, refresh or session endpoint. The app never calls Supabase `signUp` or installs backend-issued tokens with `setSession`.
5. Login, restored sessions and SDK auth events accept only `app_metadata.role === 'traveller'`. Other roles are rejected and signed out locally. This is a UI gate; backend JWT verification and authorization enforce access. The display name comes from `user_metadata.display_name`, falling back to the full email. The client never selects or submits a role.

Errors use fixed translated messages. Login does not distinguish an unknown email from an incorrect password. Supabase reports an unconfirmed email only after the email and password were correct, so showing the confirmation step reveals nothing to someone guessing. Signup validation/conflict messages do not identify a registered NIC. Neither the client nor backend body logging may capture signup payloads. The NIC helper note is intentionally omitted from the form.

## Persistent native sessions

One lazy Supabase SDK client uses `persistSession: true`, `autoRefreshToken: true`, `detectSessionInUrl: false` and `processLock`. Expo SecureStore holds the session on native platforms; chunks are at most 1600 UTF-8 bytes with a bounded SecureStore journal for interrupted writes and deletion. Values exceeding 51,200 Unicode code points fail explicitly. There is no plaintext or memory session fallback. Storage failures fail authentication with a generic error. Follow the SecureStore backup configuration in the Expo plugin.

Sessions persist through the SDK; the app adds no short session lifetime. Access-token expiry is handled by Supabase refresh and is separate from a session limit. Supabase project settings, token revocation and storage availability still govern session validity. AppState starts automatic refresh in the foreground and stops it outside the foreground. Listener cleanup stops refresh and removes subscriptions. The 30-second login timeout limits an individual attempt, not session duration; late successful attempts are cleaned up before newer SDK mutations.

AuthProvider subscribes before restoring storage. Revisions prevent stale actions/restoration from replacing newer events. Tokens stay out of React context, navigation and query keys. Protected adapters retrieve the current access token on demand and send `Authorization: Bearer ...`; public calls do not acquire a token. Backend 401 recovery retains `requestLogin()` to sign out and return to Auth.

Logout uses Supabase `signOut({scope: 'local'})`. Private contact queries are cancelled/removed on sign-out or account change; report drafts and receipts are cleared by owner changes. Owner-bound contact/report callbacks cannot apply prior-account results. Public queries can remain cached. No server logout endpoint is called.

## Feature data and platform scope

`EXPO_PUBLIC_DATA_MODE=mock` retains synthetic map, route, report, voice and status fixtures while authentication stays real. Emergency contacts are intentionally unavailable in mock data mode for real accounts; API mode uses backend contacts. Old device demo contacts are neither loaded nor migrated, and this change does not erase device data. SOS location sharing requires a backend and `EXPO_PUBLIC_APP_URL` for the recipient's tracking page.

Web authentication remains explicitly blocked in `supabaseClient.ts`. Step 7 browser session storage was skipped: no localStorage session path is enabled. Existing native session storage and its rejection of web remain unchanged.

The backend verifies access tokens against its Supabase issuer/JWKS, expiry and audience `authenticated`; role comes from `app_metadata`. Password recovery, OAuth and profile editing are outside this flow. Email confirmation uses a typed code, not a link, so the app needs no deep links.
