# Run the hosted workspace

The hosted app is separate from the local workspace. For free multi-user signup with Google, follow [public deployment](public-google.md#deploy-the-open-service). The private and paid modes below use Supabase Auth, a TOTP authenticator and a shared MCP endpoint. Choose private self-registration, a pre-provisioned private user or the Stripe test pilot. The local app continues to run with `python3 app.py`.

## Private workspace on the free tiers

For a pre-provisioned user, set `PURSUIT_OWNER_ID` to the single allowed Supabase Auth user UUID in the service environment. Also set `PURSUIT_OWNER_EMAIL` to that user's confirmed email before deploying. Private mode requires both settings. Disable public signups, anonymous access and manual identity linking. Keep email confirmation enabled. Both login methods require an authenticator. With this ID set, omit all three Stripe variables and skip checkout. Billing routes are disabled. The paid pilot configuration below still applies to deployments without an owner ID.

Set the Supabase Site URL to the hosted origin. Allow the full HTTPS URLs for `/reset-password/callback/*` (one opaque segment) and `/auth/google/callback`. Keep access logs disabled for authentication links. Recovery uses a sealed verifier valid for at most an hour and a matching one-time Supabase code. The latest email can be opened on another device. Verification still requires the enrolled authenticator. Recovery revokes connector grants.

### Private self-registration on an empty project

1. Keep public signup off during setup. Confirm the private tables and Auth user list are empty. Use the dedicated `pursuit_render` database role. In a private copy of [the signup migration](../hosted/private-signup.sql), replace `OWNER_EMAIL_SHA256` with the SHA-256 hex digest of the trimmed lowercase invited email. Run as project administrator. The trigger rejects all other registrations and pins the first invited UUID. Keep the digest and email out of git.
2. Add the exact HTTPS `/sign-up/confirmed` redirect. Set `PURSUIT_OWNER_ID=signup` and `PURSUIT_OWNER_EMAIL` on Render. Verify the trigger before enabling Supabase signups. Keep email confirmation enabled. Leave anonymous login and manual linking disabled.
3. Start [Codex OAuth signup](ai-clients.md#hosted-codex) or visit `/sign-up` directly. For OAuth signup, open the confirmation link in the initiating browser to continue to MFA and client consent. Standalone signup requires signing in after confirmation. Both paths use the same Supabase redirect and require the pinned account and authenticator.
4. To close registration, disable new users in Supabase first. Switch the environment setting to the pinned UUID. Deleting the Auth login does not transfer the workspace or release the registration slot.

For [Google sign-in](https://supabase.com/docs/guides/auth/social-sign-in/auth-google), create a web OAuth client for the site, register the Supabase Google provider callback (`https://<project>.supabase.co/auth/v1/callback`), and enter the ID and secret only in the Supabase provider settings. Use the confirmed owner's Google address. Set `GOOGLE_LOGIN_ENABLED=true` on the web service once configured. To disable Google, unset that flag and disable the provider.

Use an isolated PostgreSQL login that owns the `pursuit_private` schema. Keep this schema outside Supabase's exposed schemas. Use the session pooler with verified TLS, a generated Fernet cookie key and the Supabase publishable key. Set each callback as described in [AI clients](ai-clients.md). Keep all deployment values in the service secret settings.

### Session pooler TLS

The app uses the [Supabase database CA](https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt) for hosts under `.pooler.supabase.com` and the system CA store for other PostgreSQL servers. Both use `verify-full`. Before the bundled certificate expires on April 26, 2031 or when Supabase rotates the CA, verify the replacement from **Database → Settings → SSL configuration**, update `hosted/prod-ca-2021.crt` and redeploy.

## Free-tier deployment

The steps below describe the paid test pilot. For private signup, use the [registration procedure](#private-self-registration-on-an-empty-project) instead of creating a user in the dashboard. Skip Stripe setup and checkout for both private modes. Configure Render manually for private mode because the example blueprint prompts for Stripe keys.

Use a Render Free web service for the app and a Supabase Free project for PostgreSQL and Auth. Use the included Render HTTPS hostname. The Render filesystem is ephemeral, so hosted data lives in a private PostgreSQL schema. Free Render services can take about a minute to wake after inactivity. Open the website before connecting Claude or testing checkout. Supabase can pause after a week of inactivity. [Render free-tier limits](https://render.com/docs/free) · [Supabase Free limits](https://supabase.com/pricing)

1. **Supabase.** Create a Free project. Enable email/password with Basic MFA and turn off public user registration for the pilot. In Auth Users, create a confirmed pilot user with a private, unique initial password. The first sign-in enrolls a TOTP authenticator. Use an asymmetric ES256 or RS256 signing key so the app can verify browser sessions with the published JWKS. Leave Supabase's OAuth server disabled. Each connected client gets a separate Pursuit Kit OAuth grant. [Supabase TOTP](https://supabase.com/docs/guides/auth/auth-mfa/totp) · [Supabase signing keys](https://supabase.com/docs/guides/auth/signing-keys)
2. **Database.** Use the Supabase **Session pooler** PostgreSQL connection string. Render can use the pooler's IPv4 connection. The app requires verified TLS and creates the `pursuit_private` schema on first startup. Keep that schema out of Supabase's exposed Data API schemas. [Supabase connection options](https://supabase.com/docs/guides/database/connecting-to-postgres)
3. **Stripe.** In a test environment, create an active recurring **CA$15/month** price and enable the test customer portal. Add a signed webhook at `https://<host>/billing/webhook` for `checkout.session.completed`, `invoice.paid`, `invoice.payment_failed`, `customer.subscription.updated`, `customer.subscription.deleted`, `charge.refunded`, `charge.dispute.created`, and `charge.dispute.closed`. Configure test credentials only. A Checkout redirect shows progress, and the signed webhook grants paid access after confirming the current paid invoice and subscription. [Stripe test mode](https://docs.stripe.com/testing) · [Stripe subscription webhooks](https://docs.stripe.com/billing/subscriptions/webhooks)
4. **Render.** Create a Free web service using [render.yaml](../render.yaml), or copy its build and start commands. Set the values from [hosted.env.example](../hosted.env.example). Render supplies the public URL unless you explicitly set `PUBLIC_URL`. Generate the cookie encryption key locally with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` and place it in the service's secret environment settings. Store Stripe and database credentials there as well.
5. **Chat clients.** [Configure the exact callback for each client](ai-clients.md#one-hosted-workspace-for-all-clients) in the Render environment. Enable connected career editing in the profile to grant access to source excerpts. Sign in on the Pursuit Kit website, enroll your authenticator, save a career profile, and complete Stripe test checkout. In Claude, add a custom connector with `https://<host>/mcp` and approve the OAuth request using the same website session. The default supported callback is `https://claude.ai/api/mcp/auth_callback`. If your Claude surface presents a different callback, verify it against the provider's documentation before setting `CLAUDE_REDIRECT_URI`. [Claude custom connector setup](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)

Ask Claude to tailor a resume to a pasted job description. The connector fetches relevant evidence, accepts a cited draft and returns its review link. Review, edit and approve in chat or on the website. Test both temporary downloads from chat. Approved resumes have **Print / Save PDF** and **Download Word (.docx)**. Customer data and the approved document exports are still available to the signed-in owner after paid access expires.

## Diagnose a failed sign-in

Record the time in UTC, the browser path without its query string, and the short reference on the error page. Search the hosted service logs for that reference. Keep access logs disabled. Never copy raw provider messages, cookies, email links, credentials or request bodies into an issue.

The reference includes the operation, upstream status and a safe error category. Missing or suspended accounts share the public credentials category. Only operator logs distinguish those codes.

| Operation | What happened | What to check |
| --- | --- | --- |
| `password_sign_in` | The password exchange failed before Pursuit Kit checked the account UUID or MFA. | Check the status and [Supabase Auth code](https://supabase.com/docs/guides/auth/debugging/error-codes). `invalid_credentials` cannot establish whether an account exists. `email_not_confirmed` requires email confirmation. |
| `factor_lookup` | The service could not read the account's factors from Supabase. | Inspect the failed Auth user lookup. A password reset may be unrelated. |

For status 429, pause retries. Status 0 means the HTTP client failed before receiving a response. For unknown codes or 5xx responses, match the time and operation in Supabase Auth logs. Check the configured project and publishable key pairing privately if the gateway rejects requests. A successful Codex OAuth discovery check alone cannot validate the upstream identity provider.

## Forgot-password email

For an owner-only pilot, Supabase's default SMTP sends reset mail to project organization members. It currently limits sending to two messages per hour. Use the project owner's email as the pilot sign-in to test that route at no added charge. Add `https://<host>/reset-password/callback/*` to Supabase's redirect allowlist, then enable `RECOVERY_EMAIL_ENABLED=true` after checking delivery. Supabase sends the email directly. Render needs no mail account. The existing TOTP factor is still required. [Supabase email delivery limits](https://supabase.com/docs/guides/auth/auth-smtp)

For the paid pilot allow the exact `/reset-password/callback` URL without a ticket and use the requesting browser. For customer email, connect custom SMTP and verify a sender before opening up the pilot. A free sending allowance can work if you already control a domain. For example, Resend's test sender delivers only to your own account email. Keep recovery disabled for external testers until a verified sender is configured, and use the project owner's manual pilot recovery process. [Resend test-sender limits](https://resend.com/docs/knowledge-base/403-error-resend-dev-domain)

## Local test

Create `.env.hosted` from the example. Use loopback HTTP and SQLite for local testing, with real test providers only when you have their credentials. The public deployment requires HTTPS and persistent PostgreSQL.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-hosted.txt -r requirements-test.txt
.venv/bin/python -m playwright install chromium
mkdir -p .pursuit-kit
.venv/bin/python -m unittest discover -s tests/hosted -v
.venv/bin/python -m uvicorn hosted.web:create_app --factory --env-file .env.hosted --no-access-log
```

The automated tests substitute the Supabase and Stripe API responses. They verify the website and MCP share an account, password-only sessions cannot access profiles, a valid Stripe test webhook activates the mapped account, a replay does not extend access, OAuth rejects wrong PKCE proofs and reuse, and the same owned draft exports in both formats. Provider dashboards, email delivery, and real client connections remain end-to-end pilot checks.

## Sign-in and payment flow

```mermaid
flowchart LR
    Browser[Website sign-in] --> MFA[Password and authenticator]
    MFA --> Account[Private Pursuit Kit account]
    Stripe[Stripe test payment] --> Account
    Claude[Connected AI client] --> Consent[Authorize in the same website session]
    Consent --> Account
    Account --> Review[Review and approve cited draft]
    Review --> Files[PDF and Word]
```
