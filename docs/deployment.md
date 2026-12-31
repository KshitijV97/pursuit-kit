# Deployment

Host Pursuit Kit so AI clients can reach it over the internet. You need a [Render](https://render.com) web service and a [Supabase](https://supabase.com) project. Both have free plans.

If you only want to use Pursuit Kit yourself, the [local app](../README.md#clone-and-start) is simpler and needs no hosting.

## Choose a setup

```mermaid
flowchart TD
    Q{Who will use it?}
    Q -->|Any verified email| D[Public with email]
    Q -->|Google accounts| A[Public with Google]
    Q -->|Only me| B[Private]
    Q -->|Testing payments| C[Paid pilot]
```

| | Public with email | Public with Google | Private | Paid pilot |
| --- | --- | --- | --- | --- |
| **Users** | Anyone with a verified email | Anyone with a verified Google account | One invited person | Users you create |
| **Sign-in** | Password and authenticator | Google | Password and authenticator, Google optional | The same as private |
| **Payment** | None | None | None | Stripe test mode only |
| **Key setting** | `PURSUIT_PUBLIC_SIGNUP=true` | `PURSUIT_PUBLIC_GOOGLE=true` | `PURSUIT_OWNER_ID` and `PURSUIT_OWNER_EMAIL` | Three `STRIPE_TEST_…` settings |

Give each setup its own Supabase project, cookie key and address. Don't turn a private deployment into a public one.

## Steps for every setup

### 1. Create the Supabase project

- Use an **ES256 or RS256** signing key. [Supabase signing keys](https://supabase.com/docs/guides/auth/signing-keys)
- Copy the **Session pooler** connection string. It works from Render.
- Use a dedicated database login that owns the `pursuit_private` schema. The app creates the schema and its tables on first start.
- Keep `pursuit_private` out of the exposed Data API schemas.
- Set the Site URL to your site's address.
- Turn off anonymous sign-in, manual identity linking and Supabase's own OAuth server.

### 2. Create the cookie key

The public Blueprint generates one for you. Otherwise, run this after installing `requirements-hosted.txt`:

```sh
.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

### 3. Create the Render service

Keep all settings in Render's environment, never in Git. The [reference](reference.md#hosted-settings) explains each one. Every setup needs `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` and `HOSTED_COOKIE_KEY`. Render supplies the site address unless you set `PUBLIC_URL` for your own domain.

Then follow the section for your setup.

## Public with email

Use a dedicated Supabase project. Each confirmed user receives a separate workspace identified by their Supabase UUID after authenticator verification.

1. Keep signups off during setup. Enable email and password, mandatory email confirmation and TOTP. Configure custom SMTP for recipients outside your Supabase team and set signup rate limits.
2. Allow the exact HTTPS redirect ending in `/sign-up/confirmed`. For optional password recovery, allow `/reset-password/callback` and enable `RECOVERY_EMAIL_ENABLED`. Finish recovery in the initiating session.
3. Deploy [the email Blueprint](../render-email.yaml) with `PURSUIT_PUBLIC_SIGNUP=true`. Omit owner, Stripe and `PURSUIT_PUBLIC_GOOGLE` settings. Leave the existing Google service unchanged.
4. Skip the private registration trigger. If you installed it by mistake on this empty project, run [open-signup.sql](../hosted/open-signup.sql) as administrator to remove the trigger before opening signup.
5. Enable new users in Supabase. Test [desktop onboarding](desktop-onboarding.md) or [browser authorization](ai-clients.md#private-workspace) with two inboxes and check profile isolation. To pause registration, disable new signups in Supabase.

## Public with Google

1. In Google Cloud, create a web OAuth client. Set its redirect address to `https://PROJECT.supabase.co/auth/v1/callback`.
2. Set the branding homepage to your site and link its `/privacy` page. Finish Google's production publishing steps.
3. In Supabase, enable **Google only**, enter the Google client ID and secret, and allow new signups. [Supabase Google guide](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)
4. In Supabase, allow the redirect `https://YOUR-HOST/auth/google/callback`.
5. Deploy [`render-public.yaml`](../render-public.yaml) as a new Blueprint. Leave owner, Stripe and recovery settings empty.
6. Set `PUBLIC_SUPPORT_EMAIL` and read your `/privacy` page to check that it matches what you do. Decide how you will handle deletion requests, because there is no delete button yet.
7. Add rate and request size limits in front of sign-in, registration and `/mcp`. The app doesn't limit request rates itself.
8. Run the [deployment checks](testing.md#check-a-real-deployment) with **two** Google accounts.

Do not run `private-signup.sql` here. To pause new signups, turn them off in Supabase. To go offline, suspend the Render service.

## Private

Create the Render service by hand with the build and start commands from [`render.yaml`](../render.yaml). The Blueprint itself asks for Stripe keys you don't need.

There are two ways to add the owner.

**Create the owner yourself**

1. In Supabase, turn off public signups and create the user with a confirmed email.
2. Set `PURSUIT_OWNER_ID` to that user's UUID and `PURSUIT_OWNER_EMAIL` to their email.

**Let the owner sign up**

1. Start with an empty project and keep signups **off**.
2. Create a database role called `pursuit_render` for the app, and let the app start once so the schema exists.
3. In a private copy of [`private-signup.sql`](../hosted/private-signup.sql), replace `OWNER_EMAIL_SHA256` with the SHA-256 of the lowercase email address. Run it as the project administrator. Never commit the email or its hash.
4. In Supabase, allow the redirect `https://YOUR-HOST/sign-up/confirmed` and keep email confirmation on.
5. Set `PURSUIT_OWNER_ID=signup` and `PURSUIT_OWNER_EMAIL`.
6. Check that the trigger exists, then turn on signups. The trigger rejects every other address.
7. After the owner joins, turn signups off and replace `signup` with their UUID.

Deleting the Supabase user later does not free the place or move the workspace.

**Google sign-in** is optional. Set up the Google client as in the public steps, allow the same callback and set `GOOGLE_LOGIN_ENABLED=true`. The owner still needs an authenticator code.

## Paid pilot

This tests subscriptions with fake money. Live Stripe keys are refused. See the [billing plan](plans/hosted-billing.md) for the reasoning.

1. In Supabase, turn off public signups and create confirmed users with unique first passwords.
2. In Stripe **test mode**, create an active CA$15 monthly price and enable the customer portal.
3. Add a webhook to `https://YOUR-HOST/billing/webhook` for these events:

   ```text
   checkout.session.completed
   invoice.paid
   invoice.payment_failed
   customer.subscription.updated
   customer.subscription.deleted
   charge.refunded
   charge.dispute.created
   charge.dispute.closed
   ```

4. Deploy [`render.yaml`](../render.yaml) and enter the Stripe test values.

Access starts when the signed webhook confirms a paid invoice, not when the browser returns from checkout. After access ends, users can still download approved resumes and their data.

## Connect AI clients

Claude.ai, Codex, Claude Code, OpenCode and Antigravity work with the default settings. Two clients may need the exact return address from their own setup screen:

| Client | Setting |
| --- | --- |
| [ChatGPT](https://developers.openai.com/plugins/build/auth) | `CHATGPT_REDIRECT_URI`, if it differs from the default |
| [Gemini](https://developers.google.com/connected-apps/mcp/oauth) | `GEMINI_REDIRECT_URI`. Gemini stays off until you set it. |

Restart after a change. Never use wildcards. Then share the [connection guide](ai-clients.md) with your users.

## Password reset email

For private and paid setups:

1. Allow the redirect in Supabase: `https://YOUR-HOST/reset-password/callback/*` for private, or `https://YOUR-HOST/reset-password/callback` for paid.
2. Send a test email and check that it arrives.
3. Set `RECOVERY_EMAIL_ENABLED=true`.

Supabase's built-in email only reaches members of your Supabase organization and sends very few messages per hour. Set up [custom SMTP](https://supabase.com/docs/guides/auth/auth-smtp) before inviting anyone else.

## Static setup guide

Build the public instructions for Cloudflare Pages from reviewed origins:

```sh
.venv/bin/python scripts/build_guide.py --output dist/guide \
  --google-origin https://pursuit-kit-public.onrender.com
```

Add `--email-origin` (and optionally `--email-auth-origin` for exact Mac harness
lines) when an email workspace is verified. The script emits only enabled
workspaces, hashed assets and a restrictive `_headers` CSP. Ordinary unit tests
use the explicit `--test-fixture` flag for loopback origins; production builds
reject local or unreviewed hosts. See the [migration plan](plans/cloud-run-migration.md)
for the staged rollouts.

## Container image

The runtime image installs `requirements-hosted.txt` only and runs as UID
`10001` with an explicit file allowlist. Build and smoke-test it locally:

```sh
docker build --platform linux/amd64 -t pursuit-kit:local .
.venv/bin/python scripts/smoke_container.py --image pursuit-kit:local
```

The smoke check starts the container read-only with temporary storage, a changed
`PORT`, synthetic settings and a local SQLite smoke database. It checks readiness,
discovery, the MCP challenge, Google plugin archives, PDF/DOCX generation and
graceful SIGTERM. For Cloud Run readiness, set `SCHEMA_MODE=verify` and run the
bootstrap command once before the first release.

## Cloud Run and static guide rollout

The staged migration plan is in [Cloud Run plan](plans/cloud-run-migration.md).
Local implementation exists for readiness probes, explicit schema bootstrap,
the runtime container and the static Pages guide; the live service remains on
Render until the operator runbooks below are approved and completed.

- [Cloud Run release scripts](../deploy/cloud-run/README.md): dry-run by
  default, explicit `--apply`, pinned image digests and numeric secret versions.
- [M6 Google Cloud setup](../deploy/cloud-run/m6-setup.md), using OpenTofu
- [M6 isolated email pilot](../deploy/cloud-run/m6-email-pilot.md)
- [M7 Google cutover and rollback](../deploy/cloud-run/m7-google-cutover.md)

New hosted services and their data [stay in India](../deploy/cloud-run/README.md#where-data-lives). Create every new Supabase project in **South Asia (Mumbai)**.

Pending origins are placeholders until live verification: `P` is the Pages
guide origin, `E` the isolated email Cloud Run origin and `G` the migrated
Google Cloud Run origin. Do not switch public links from the Render hostname
before the matching runbook signs off.

On Cloud Run set `SCHEMA_MODE=verify` and run `python -m hosted.bootstrap` once
as an isolated job with a provisioner identity before the first release. Keep
`INLINE_CONNECT_LOGIN=false` until the deployment's flows are verified. Runtime
logging emits only allowlisted structured events; exclude sensitive managed
request logs at the sink and retention policy before real users as described in
the [release guide](../deploy/cloud-run/README.md#privacy-logs-and-cost-controls).

## Run it on your computer

Use this to work on the hosted code. Copy `hosted.env.example` to `.env.hosted` and fill in the Supabase values, a cookie key and one setup from the table above.

```sh
.venv/bin/python -m pip install -r requirements-hosted.txt
mkdir -p .pursuit-kit
.venv/bin/python -m uvicorn hosted.web:create_app --factory --env-file .env.hosted --no-access-log
```

It uses SQLite and `http://127.0.0.1:8000`. The [automated tests](testing.md) need none of this.

## Day-to-day operation

- **Release:** merge to `main` after the checks pass. Compare the commit in Render with GitHub, then run the [deployment checks](testing.md#check-a-real-deployment).
- **Sleeping services:** Render's free service takes about a minute to wake. Supabase can pause a free project after about a week without activity.
- **Logs:** keep access logs off, as in the start command. URLs can contain sign-in codes and download links.
- **Database certificate:** the bundled Supabase certificate expires on **April 26, 2031**. Before then, or if Supabase rotates it, download the new one from the database SSL settings, replace [`hosted/prod-ca-2021.crt`](../hosted/prod-ca-2021.crt) and redeploy.
- **Backups:** `/account/data` exports one user's data. It does not replace a database backup.

## Diagnose a failed sign-in

Note the time and the short reference on the error page, then search the Render logs for that reference.

| Log entry | Meaning | Check |
| --- | --- | --- |
| `password_sign_in` | Supabase refused the email and password | The code in the log. `email_not_confirmed` means the user must confirm first. [Supabase error codes](https://supabase.com/docs/guides/auth/debugging/error-codes) |
| `factor_lookup` | The authenticator list could not be read | The user lookup in Supabase Auth logs |
| `status=429` | Too many attempts | Wait before retrying |
| `status=0` | No reply from Supabase | Network, project address and whether the project is paused |

Never copy passwords, cookies, email links or raw provider messages into an issue.
