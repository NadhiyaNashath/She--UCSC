# Email confirmation at signup

New accounts must confirm their email address before they can log in. Supabase emails a short code, and the user types it into the app. A code is used instead of a link because the app has no deep links: a link would open a browser, not SafeStep.

## How it works

1. The app sends the signup form to FastAPI (`POST /auth/signup`).
2. FastAPI checks the NIC format and creates the user with `email_confirm: false`. It then calls Supabase `resend({type: "signup"})`, which emails the code. Users created through the admin API get no email automatically.
3. The response includes `email_confirmation_required: true`. The app tries to log in, and Supabase answers `email_not_confirmed`.
4. The app shows **Confirm your email**. The user types the code, and the app calls `verifyOtp`. Supabase confirms the account and returns a session, so she is signed in.
5. **Send a new code** asks Supabase for another code, at most once a minute. A user who never confirmed sees the same step on her next login.

**Accounts created before this change** were created confirmed, so they are not affected.

The backend switch is `SIGNUP_EMAIL_CONFIRMATION` (default `true`). Set it to `false` only for a demo that has no email provider. Accounts are then created confirmed, as before.

## Supabase setup

Do these steps in the Supabase dashboard for the project FastAPI and the app use. Menu names may differ slightly between dashboard versions.

### 1. Turn on "Confirm email"
**Authentication → Sign In / Providers → Email**
- **Confirm email:** ON. Without it, Supabase logs unconfirmed users in anyway.
- **Email OTP Expiration:** `3600` seconds (1 hour) is a sensible value.
- **Email OTP Length:** `6`. The app accepts 6 to 10 digits.
- Leave **Allow new users to sign up** as it is today. FastAPI creates accounts with the admin key, not public signup.

### 2. Set up custom SMTP (required for real users)
Supabase's built-in email service is for testing only. It sends to the project's **team members' addresses only**, and only a few emails per hour. Real users get nothing until you add your own provider.

**Authentication → Emails → SMTP Settings** (or **Project Settings → Authentication → SMTP**):
1. Turn on **Enable custom SMTP**.
2. Fill in the provider's details:
   - **Host, port, username, password:** from the provider.
   - **Sender email:** an address on a domain you verified with the provider, e.g. `no-reply@yourdomain.lk`.
   - **Sender name:** `SafeStep`.
3. Providers that work well:
   - **Resend** or **Brevo**: free tiers, easy domain verification.
   - **SendGrid** or **Amazon SES**: also common.
   - **Gmail with an app password** (`smtp.gmail.com`, port 465 or 587) works for a small demo. It has daily limits and may land in spam.

### 3. Change the "Confirm signup" email to show the code
**Authentication → Emails → Templates → Confirm signup**

The default template sends a link. Replace it with the code, `{{ .Token }}`:

- **Subject:** `Your SafeStep confirmation code`
- **Body:**

```html
<h2>Confirm your email</h2>
<p>Enter this code in the SafeStep app to finish creating your account:</p>
<p style="font-size:28px;font-weight:bold;letter-spacing:6px">{{ .Token }}</p>
<p>The code expires in 1 hour.</p>
<p>If you didn't create a SafeStep account, you can ignore this email.</p>
```

The default template also contains `{{ .ConfirmationURL }}`. Remove it: it would open a web page instead of the app.

### 4. Raise the email rate limit
**Authentication → Rate Limits**
- Once custom SMTP is on, raise **Rate limit for sending emails** to fit expected signups (e.g. 30–100 per hour).
- Supabase separately allows **one email per address per minute**. The app's 60-second wait on **Send a new code** matches this.

### 5. Configure the backend
In `project/.env`:

```
SIGNUP_EMAIL_CONFIRMATION=true
```

Restart FastAPI. No app (`frontend/.env`) change is needed.

## Test it
1. Create an account in the app with an email address you can read.
   - **Expected:** the **Confirm your email** screen appears and the email arrives with a 6-digit code.
2. Enter a wrong code.
   - **Expected:** *"That code is wrong or has expired…"*
3. Enter the right code.
   - **Expected:** you are signed in and see Home.
4. Create a second account, close the app without confirming, then log in.
   - **Expected:** the confirmation step appears again. **Send a new code** sends a fresh email.
5. In **Authentication → Users**, check that the new user's email shows as confirmed only after step 3.

## Troubleshooting
| Problem | Likely cause |
|---|---|
| No email arrives | Custom SMTP isn't set up (the built-in service only sends to team members), or it landed in spam. Check **Authentication → Logs** (or **Logs → Auth**) |
| The email has a link, not a code | The **Confirm signup** template still uses `{{ .ConfirmationURL }}`. Use `{{ .Token }}` |
| Login works without confirming | **Confirm email** is off in Supabase, or `SIGNUP_EMAIL_CONFIRMATION=false` in `project/.env` |
| The backend logs `confirmation_email_failed` | Supabase refused to send. Usually the email rate limit or an SMTP error; the Auth logs show which. The account exists, and the user can tap **Send a new code**. If the logs say signups are not allowed, turn on **Allow new users to sign up**; the app still never calls public signup |
| "Too many codes requested" | Supabase's once-a-minute limit per address, or the hourly email limit (step 4) |
