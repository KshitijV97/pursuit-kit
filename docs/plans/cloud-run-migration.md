# Pursuit Kit migration to Cloudflare Pages and Cloud Run

**Status** · Proposed implementation plan for OpenCode Build or Claude Code. Based on `KshitijV97/pursuit-kit` at `7f04996` (PR #67). This document does not change the live deployment.

**Target outcome** · Someone starting from an AI client can connect, verify identity, give consent and return to the client without passing through a Render loading page. A visitor who needs setup instructions gets them immediately, even if the API is asleep. Returning clients with valid grants can start working without another browser login.

**Recommended order** · Build the static guide and container locally. Pilot the new **email** service on Cloud Run with an isolated Supabase project. Prove cold-start performance and account isolation. Move the existing **Google** service last, preserving its Supabase project and account UUIDs. Keep Render functional until the replacement passes real client checks.

[Cost](#1-cost-decision-before-provisioning) · [Architecture](#2-architecture-and-data-boundaries) · [Implementation stages](#3-work-order-for-a-coding-agent) · [Tests](#4-verification-contract) · [Run in OpenCode or Claude Code](#5-start-implementation-from-opencode-go-or-claude-code)

## 1. Cost decision before provisioning

Choose one track explicitly. Both share the guide, readiness protocol and client improvements. The implementation agent can build and test both locally without credentials.

| Track | Public entry point | API, auth and MCP | Trade-off |
| --- | --- | --- | --- |
| A · No new billing account | Cloudflare Pages Free on `pages.dev` | Existing Render Free service and Supabase Free. Use the separate email Blueprint only if quotas permit. | Instant instructions. Direct clients still wait when Render sleeps and can see Render UI. |
| B · Remove Render from the user path | Same static site | Cloud Run with request-based billing and zero minimum instances, Supabase Auth and Postgres | Requires Google Cloud billing approval. Cold starts remain possible. No guaranteed zero-dollar cap. |

**Default until a spending decision** · Do local implementation only. If a hard zero-charge requirement remains, choose A or the existing local MCP option. No custom domain purchase, permanent warm instance, scheduled keep-alive, paid email plan or always-on proxy is assumed.

Before choosing B, document account-specific free allowances, current consumption, region, tax and overage behavior. Cloud Run compute and requests, internet egress, Artifact Registry, Cloud Build, Secret Manager, logs, Cloud Run jobs, SMTP and Supabase have independent limits. A budget alert or an instance limit does not cap the bill. A verified SMTP sender may require an existing domain. Check whether the Google and private projects already consume the Supabase free-project allocation. If no slot is available, leave email provisioning blocked. Never reuse a private project to fit a quota.

Use the [Cloud Run pricing page](https://cloud.google.com/run/pricing), [Google Cloud free usage](https://cloud.google.com/free/docs/free-cloud-features), [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/), [Supabase pricing](https://supabase.com/pricing), [custom SMTP guide](https://supabase.com/docs/guides/auth/auth-smtp) and [Render Free limits](https://render.com/docs/free). Record the date and source of each number used in the release record.

Estimate each service separately, then aggregate shared quotas. For example, 1,000 visits with one 3-second billable startup each at 1 vCPU and 512 MiB would add about 3,000 vCPU-seconds and 1,500 GiB-seconds before request processing, billing rounding, build and network costs. Replace assumptions with measured instance time. Include abuse of public endpoints in the estimate.

## 2. Architecture and data boundaries

```mermaid
flowchart LR
    U[User] --> P[Cloudflare Pages setup guide]
    P -->|One anonymous readiness check| H[Selected API origin]
    U --> C[Codex, Claude Code or OpenCode]
    C -->|Direct HTTPS /mcp| H
    C -->|OAuth in browser| H
    H -->|Identity and MFA| A[Supabase Auth]
    H -->|Session pooler with verified TLS| D[Supabase Postgres]
    A -->|Confirmation and recovery| S[SMTP provider]
    H -->|Exact registered callback| C
    H -->|Approved PDF or DOCX| U
```

- Pages serves public instructions only. Keep signed-in HTML, email forms, OAuth, discovery, MCP, account data, review and exports on **one canonical backend origin per deployment**. Avoid cross-site cookies, an extra proxy and an application rewrite.
- The Google and email choices identify different workspaces. Label both and show the selected hostname. A matching email does not link accounts or copy data. A new email deployment cannot open existing Google resumes.
- Direct MCP clients can skip Pages. Their first request must work from cold without needing a browser warm-up. A Pages click can overlap startup with reading instructions. It cannot fix a direct client's timeout.
- Keep the Python 3.12 Starlette app, FastMCP stateless HTTP and JSON responses, Supabase, SQLAlchemy, ReportLab and DOCX generation. AI inference stays in the user's client. No new model key, queue, cache, React app or service worker is needed.
- Preserve approval, evidence checks, per-owner access, explicit client consent, optional career editing, revocation and expiring downloads. Local `app.py` and `local_mcp.py` remain usable offline independently of hosting.

### Origin map

Use **G** and **E** below as the canonical Google and email API origins and **P** as the Pages origin. Use HTTPS, no paths or trailing slash, and a fixed reviewed value per environment. Free provider hostnames are adequate.

| Value | Google | Email |
| --- | --- | --- |
| `PUBLIC_URL` and issuer | G | E |
| Remote endpoint and resource | G + `/mcp` | E + `/mcp` |
| Deployment flag | `PURSUIT_PUBLIC_GOOGLE=true` | `PURSUIT_PUBLIC_SIGNUP=true` |
| Supabase Site URL | G | E |
| Allowed app redirects | G + `/auth/google/callback` | E + `/sign-up/confirmed`, optionally E + `/reset-password/callback` |
| User authentication | Verified Google identity | Verified email, password and TOTP |
| Client return addresses | Current validated callback rules | Existing exact configured callbacks and fixed ports |
| Mac harness | Use direct OAuth for Google | `PURSUIT_ORIGIN=E`, `PURSUIT_AUTH` set to the email Supabase project origin |

Google Cloud OAuth's provider callback stays at `https://PROJECT.supabase.co/auth/v1/callback` if that Supabase project remains the same. It differs from the application's return URL. Neither points at Pages. Preserve `/mcp` without a trailing slash, both protected-resource discovery paths and the authorization-server discovery document.

## 3. Work order for a coding agent

Start at the first incomplete stage. Work in small reviewable changes. Mark a stage complete only when its acceptance checks pass. Use `docs/plans/cloud-run-progress.md` as a short, secret-free log created during implementation. Track stage ID, commit or diff, files, tests with counts, verified behavior, skipped checks, blocker and next action. Separate **implemented locally**, **verified in staging** and **live**. Never infer a live result from a mock.

| ID | Deliverable | Depends on | Local completion check |
| --- | --- | --- | --- |
| M0 | Baseline and contracts | Existing checkout | Repeatable tests and sanitized metrics |
| M1 | Readiness, startup and database bootstrap | M0 | Fresh app avoids DDL in runtime mode |
| M2 | Deployable container | M1 | Non-root process, correct port, files and export smoke |
| M3 | Static connection guide | M1 | No backend dependency for initial render |
| M4 | Fewer redirects and reliable client handoff | M0, M1 | MFA, denial, consent, refresh and desktop compatibility |
| M5 | Deployment assets, CI and privacy checks | M2–M4 | Dry run and test matrix pass |
| M6 | Isolated email pilot | M5 and deployment approval | Two real test accounts and measured targets |
| M7 | Google cutover and rollback drill | M6 and cutover approval | Existing workspace, new client registration and rollback verified |

The default coding assignment covers **M0–M5** plus writing the M6–M7 runbooks. No cloud login, paid resources, production traffic, external email, pushes or releases are needed for it. Treat optional OTP work as a follow-up after the hosting baseline.

### M0 — Establish the baseline and freeze contracts

1. Read `AGENTS.md`, `docs/handoff.md`, `docs/deployment.md`, `docs/sign-in-flows.md`, `docs/ai-clients.md`, `docs/testing.md` and the tests under `tests/hosted/`. Compare the current tree with this plan. Preserve changes since PR #67 and unrelated local edits. Use a clean feature branch. Keep project data, personal configuration and provider credentials out of the agent context.
2. Confirm current behavior from `hosted/web.py:create_app`, `hosted/config.py:Settings`, `hosted/identity.py`, `hosted/connector.py:WorkspaceOAuth`, `hosted/store.py:database`, `hosted/plugins.py`, `hosted/exports.py`, `desktop/account.py`, `desktop/bridge.py` and `desktop/vault.py`. Run the local checks below and record pre-existing failures.
3. Add `scripts/measure_onboarding.py` with explicit `--origin`, `--scenario` and `--output`. Default to localhost. Require an explicit opt-in for allowed remote test origins. Use monotonic timing and a maximum of one logical attempt per invocation. Do not schedule probes. For real OAuth use a human-operated browser and collect timing marks only. Do not save HARs, request URLs, auth headers, payloads or screenshots of codes.
4. Record scenario, release ID, region, start classification, response class, elapsed milliseconds, first usable UI, discovery time, time to unauthenticated MCP challenge, time to consent, time to first successful `open_workspace`, HTTP redirects and deliberate user actions separately. Ignore human typing and inbox delays for server timing. Separate a real cold instance, an idle first request of unknown state, a warm request and a paused Supabase project. A slow response alone cannot identify the cause.
5. Use fake identity and synthetic accounts to assert the existing redirect sequence and stored permissions. Capture both signed-in and signed-out variants. Baseline the Google, email and private paths separately. Verify the existing mounted FastMCP routes without assuming client-specific redirects.

**Exit** · Baseline results exist, every changed path has a test owner, and the plan can be compared with measurements from a later release. A live baseline may be pending until operator access.

### M1 — Reduce startup work and define readiness

**Files** · `hosted/config.py`, `hosted/store.py`, `hosted/web.py`, new `hosted/bootstrap.py`, `hosted.env.example`, `tests/hosted/test_runtime.py`.

- Add a validated `SCHEMA_MODE=auto|verify`. Preserve `auto` for existing Render and test callers. Use `verify` on Cloud Run. Keep `database(url)` compatible with callers supplying a session factory. Separate engine creation, schema setup and session construction. Keep the PostgreSQL `schema_translate_map`, session pooler, `sslmode=verify-full`, bundled Supabase CA, pre-ping and SQLite test behavior.
- Today `database()` creates the schema, revokes public access and runs `Base.metadata.create_all()` at process startup. Extract these into a single explicit `python -m hosted.bootstrap` command with a provisioner identity. In verify mode, never create, alter or grant tables at startup. Use a bounded read that checks required relations in `pursuit_private` and the expected schema version or shape. A basic `SELECT 1` alone cannot detect missing tables. Never assume `create_all` upgrades columns.
- Keep the verification query lazy or in lifespan with a bounded timeout. Cache success briefly in process and coalesce simultaneous first probes. On failure return a generic 503 and retry on a later readiness request with bounded backoff. Enforce readiness for DB-dependent traffic even if callers skip the guide. Keep liveness independent. Avoid blocking the async event loop with synchronous SQL. Dispose the engine on shutdown only when the application owns it.
- Start with one Uvicorn worker, a pool of two, one overflow, a 3-second pool wait and 5-second database connection timeout. Validate bounds and keep existing defaults outside the new deployment. Calculate worst-case sessions across instances, revisions, jobs and any overlapping Render host. Two instances × three connections = six per revision before overlap. Reserve headroom and test connection return on errors.
- Register these routes **before** the final `Mount("/", app=mcp_app)`. Preserve `TrustedHostMiddleware`, existing security headers, form Origin checks and FastMCP transport validation. Use the platform's TCP startup probe initially to avoid HTTP probe Host mismatches. Verify external HTTPS independently.

| Route | Result | Behavior |
| --- | --- | --- |
| `GET /health` | 200 JSON `{"status":"alive"}` | No DB, provider, auth or account lookup |
| `GET /ready` | 200 JSON `{"status":"ready"}` or 503 JSON `{"status":"unavailable"}` | Bounded DB/schema check, no email or AI calls, `Retry-After: 5` on failure |

Set `Cache-Control: no-store`. Add an optional, validated `GUIDE_ORIGIN` for exactly P. On **ready only**, emit `Access-Control-Allow-Origin` for the exact allowed Origin and `Vary: Origin`. No credentials or wildcard. Other origins receive no CORS permission. This is a simple GET without custom headers. Do not enable CORS globally or add P to the MCP origins. Rate-limit costly work independently of CORS. Never expose identity configuration, database errors, versions or infrastructure details in public responses.

**Exit** · Test missing tables, cold concurrent requests, transient failure and recovery, untrusted Host, denied origins, no credentialed cross-origin access and no repeated DDL. Run PostgreSQL integration checks with an ephemeral database in addition to SQLite. Confirm no runtime schema privileges are required.

### M2 — Package the current service

**Files** · New root `Dockerfile`, `.dockerignore`, `scripts/smoke_container.py`, optional `deploy/cloud-run/README.md`.

- Build a Linux amd64 image from a supported, pinned Python 3.12 slim base. Install `requirements-hosted.txt` and its includes `requirements-mcp.txt` and `requirements.txt`. Validate dependency resolution and pin the release image by digest. No Qt, test browsers, local server process or desktop vault in the image.
- Allowlist the build context and explicit COPY inputs. Include `app.py`, `career.py`, `chat_tools.py`, `job_match.py`, `resume_docx.py`, the imported `hosted/` modules, `hosted/prod-ca-2021.crt` and `static/`. Resolve any new imports from the actual tree. Exclude `.git`, `.env*`, `.pursuit-kit`, local MCP settings, virtualenvs, test artifacts, personal files and credentials. No broad upload of the checkout to a remote build service.
- Use a non-root UID, unbuffered stdout, no bytecode writes and a writable temporary directory only. Do not store data on container disk. Start the factory with an exec-form wrapper so Cloud Run's injected port expands and termination reaches Uvicorn.

```dockerfile
CMD ["sh", "-c", "exec python -m uvicorn hosted.web:create_app --factory --host 0.0.0.0 --port \"${PORT:-8080}\" --workers 1 --no-access-log"]
```

- Confirm HTTPS issuer and external scheme behind the managed proxy. Never construct redirects from an arbitrary forwarded host. Configure proxy trust narrowly and test genuine proxy headers and spoofed inputs. Never weaken HTTPS checks to solve a redirect.
- Test the image with synthetic configuration, a changed port and read-only filesystem plus temporary storage. Exercise startup, readiness, sign-in HTML, CSS, both discovery paths, valid unauthorized MCP challenge, Vera fonts in ReportLab, DOCX generation, plugin ZIPs in Google mode, and SIGTERM. Test missing TLS material and missing configuration without printing secrets.
- Measure cold imports before moving them. Profile `hosted/layout.py` font registration, PDF/DOCX imports and first draft layout measurement. Defer expensive imports only if startup improves and concurrent first exports remain correct.

**Exit** · A clean build starts locally under the injected port and the same image works across replicas without sticky sessions. Record image size, RSS and peak export memory before choosing production resources.

### M3 — Serve setup instructions immediately on Pages

**Files** · New `guide/index.html`, `guide/connect.js`, `guide/styles.css`, `guide/_headers`, `guide/404.html`, `scripts/build_guide.py`, `tests/unit/test_guide_build.py`, `tests/integration/test_guide.py`. Keep `static/connect.html` as the Google backend fallback.

1. Generate a static output directory from an explicit set of release inputs. Validate each origin with a URL parser, require HTTPS and a reviewed host, and reject credentials, query, fragment, paths and ports outside the test fixture. Only include enabled origins. A build can ship with G alone. Generate public constants and escaped HTML with the same source. Never expose the build environment, database URL, keys, OAuth codes, connector grants or user data. Publish only the generated directory.
2. Put **Connect your AI client** first. Offer Codex, Claude Code, OpenCode and the existing supported alternatives. Show workspace choice, host, exact copyable `/mcp` endpoint, mode-specific instructions, permission explanation, troubleshooting and a secondary local option. Provide static text and ordinary links with JavaScript disabled. Show Mac harness installation only for eligible email workspaces and plugin downloads only where the backend serves them.
3. Keep all copyable commands derived from the selected fixed origin. The email service needs the fixed callbacks from `hosted/config.py` and the client's matching settings. The existing Google service supports its validated dynamic loopback rules. Validate the current OpenCode MCP command and callback behavior against the actual CLI before publishing instructions. Do not reuse a Google setup command on email if it picks a random port.
4. When someone selects an enabled workspace or presses Connect, start **one** readiness sequence. Display setup instructions immediately. Make a plain GET to the selected origin's `/ready` with `credentials: "omit"`, `referrerPolicy: "no-referrer"`, `cache: "no-store"` and redirects rejected. Validate status, JSON content type and exact ready marker. Render's HTML interstitial with HTTP 200 is not success.
5. Move from `idle` to `checking`, then to `ready` or `unavailable`. Announce status in an accessible live region. After 2 seconds show “Starting your workspace. You can copy the setup steps now.” Allow up to three sequential GET attempts with backoff, jitter and a shared 75-second deadline. Respect a longer Retry-After by stopping and offering manual retry. Stop on success, unexpected redirect, nontransient 4xx or cancellation. Cancel on selection change, ignore stale responses, deduplicate repeated clicks and never poll in the background after completion. Give users Retry and a direct connection option.
6. Never send an MCP POST, create an OAuth request, start sign-in, or send a confirmation email from the warm-up. Do not auto-open the backend after readiness. The client initiates OAuth so it owns the state and verifier. No arbitrary `next`, redirect URL or endpoint parameters.
7. In `_headers`, set a restrictive CSP with self-hosted scripts/styles and only enabled origins in `connect-src`. Disable framing, object embeds, base overrides and forms. Set no-referrer and nosniff. Revalidate HTML and release configuration. Cache only content-hashed assets long term. No Pages Functions, service worker or analytics required. Test production headers using HTTP, not just local files.

**Exit** · At 375, 768 and 1440 pixels, all instructions are usable with the backend offline. Test keyboard, reduced motion, clipboard failure, JS disabled, slow startup, invalid JSON, transient 503, retry cancellation and workspace switches. Assert no token-bearing requests and no cross-origin requests before selection. On track A, use the current Render endpoint until it supports M1. Without M1, give instructions without pretending the server is ready.

### M4 — Remove avoidable steps without changing consent

**Files** · `hosted/web.py`, `hosted/connector.py`, `hosted/config.py`, `desktop/account.py`, `desktop/bridge.py`, `desktop/wizard.py`, `static/connect.html`, corresponding hosted tests. Do not point identity callbacks at Pages.

**M4a · Reduce the signed-out redirect count**

- Current flow for an unauthenticated client starts at `/authorize → /connect/client?request=… → /sign-in?connect=…`. After login, `finish_login` returns to the pending consent request. The middle GET currently performs an extra 303. Extract a shared `begin_sign_in(handle)` response builder from the GET branch of `sign_in`. Validate a pending request, issue a new CSRF token and set the sealed cookie containing the handle. Render the sign-in page directly from the unsigned consent GET. Retain the standalone sign-in path and old bookmarks.
- Gate the change behind `INLINE_CONNECT_LOGIN=false` initially. Turn it on only for the new public deployments after testing. Keep all forms posting to their original absolute paths and make login errors, signup, recovery and cancellation preserve or explicitly expire the handle. Preserve the signed-in branch and the original client return validation. With the flag off, existing redirect assertions remain valid. With it on, expect one fewer internal 303.
- Email sign-in and signup can share one screen with separate forms and a single CSRF context. Preserve the desktop parser's field names, form actions, response statuses, redirect targets and fallback without JavaScript. Keep Google login's explicit action and verification through Supabase. Do not eliminate provider authorization, TOTP, PKCE or the user's Allow/Deny choice to reduce a redirect count.
- Email links that complete in another browser must still allow the original client to resume by signing in. Never echo the verifier, callback code or token. Exercise expired, replayed, mismatched and abandoned flows.

**M4b · Make the first consent useful**

- Today the initial profile fieldset and POST processing are Google-only. For an empty public email account, offer the same optional setup at consent after MFA. Update both GET and POST checks together. The existing desktop path can already save a complete profile before consent. Never overwrite it.
- Use `WorkspaceOAuth.consent(initial_profile=...)` and its account row lock. Preserve denial without creating a profile, handle a concurrent profile save, keep career-edit permission off by default and explain its wider scope. Preserve consent without profile values for clients that support setup later. Never turn a login into an automatic grant.
- Show the client label and exact return address. Keep the 600-second pending request and 120-second one-use authorization code. If a pending request expires after successful login, offer a fresh client authorization. Do not restart the user's signup.
- Keep the existing one-hour access and 30-day refresh behavior. Check scope preservation, single-use rotation and revocation. Restrict automatic retries to safe GETs. An interrupted token exchange, approval, import or email send has an uncertain outcome. Reconcile state or restart the flow without blind replay.
- For the native harness, show a cancellable connection status before interactive login if a cold service blocks the first request. Run network work off the Qt UI thread. Reuse the existing 90-second timeout as a **total** initial connection budget, not a new 90 seconds per retry. Bind Keychain entries to the selected origin and client as today.

**M4c · Optional later experiment with email codes**

Keep the existing link-based flow for the migration. Only if measurements show that confirmation links are the main source of lost sessions, test a Supabase email OTP variant in a separate test project. Confirm the provider's current signup verification API, template, expiry, resend throttling and session response. Maintain the link option for the Mac dialog. Require the separate authenticator step, keep all codes in first-party controls, and make the change independently reversible. Do not ship this experiment with the initial host switch.

**Exit** · Add both flag states to `test_codex_signup.py`, `test_public_signup.py` and `test_public_google.py`. Retain `test_desktop.py`, `test_desktop_ui.py`, `test_paid_workspace.py` and `test_local_mcp.py` coverage. Verify a returning client makes a successful MCP call without a browser when its grant is still valid.

### M5 — Deployment assets and CI

Create `deploy/cloud-run/` with a short release guide and parameterized scripts for preflight, build, bootstrap, release, smoke and rollback. Choose one environment explicitly per invocation. Default to a dry run printing only nonsecret resource names and intended changes. Require an explicit apply action, target project, region, service, mode, Git SHA and expected origin. Fail closed on mismatches. No cloud access during ordinary unit tests or pull requests.

| Setting | Starting value or rule |
| --- | --- |
| Python process | One Uvicorn worker on `0.0.0.0:$PORT`, request-based billing, CPU throttled while idle |
| Region | Mumbai (`asia-south1`), with Supabase in `ap-south-1`. [Hosted data stays in India](../../deploy/cloud-run/README.md#where-data-lives). |
| Resources | 1 vCPU, 512 MiB to start, concurrency 4, 120-second request timeout |
| Autoscaling | Minimum 0, maximum 2 per service initially. Include revision overlap in the DB budget. |
| Public access | Allow unauthenticated transport on the web service only. App authentication still protects user routes and MCP. No IAM login page in front of OAuth. |
| Runtime secrets | Secret Manager numeric versions for `DATABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` and `HOSTED_COOKIE_KEY`. Same cookie key across revisions of one deployment. |
| Nonsecret environment | `PUBLIC_URL`, `SUPABASE_URL`, `GUIDE_ORIGIN`, selected mode, `SCHEMA_MODE=verify`, tested callback settings, optional `INLINE_CONNECT_LOGIN` |
| Excluded settings | No Render URL fallback in Cloud Run, service-role key, AI provider key, Stripe or owner settings on public services |
| Mail | Configure SMTP and its secret in Supabase. Start with a verified sender, SPF/DKIM and provider rate limits. Disable link rewriting that breaks the Mac callback parser. |

**Deployment mechanics**

1. Keep build, runtime and bootstrap identities separate. Grant the runtime only secret access for the intended service and a least-privilege database role. Grant DDL only to bootstrap. Use workload identity federation for any future CI release. Never commit service-account JSON. Configure budget notifications and artifact retention before builds.
2. Use a reviewed image digest for staging and promotion. Build from a clean allowlisted context. Prefer local builds if appropriate to avoid cloud build charges. Retain the previous working digest. Test `linux/amd64` on Apple Silicon explicitly. Do not automate deployments from untrusted PRs.
3. Resolve first-deploy origin discovery with a private, secret-free placeholder service. Read the stable URL from `gcloud run services describe` and set that exact origin as `PUBLIC_URL` for the real revision. Confirm HTTPS, region and hostname. Never register a tagged revision URL as the production issuer. Set the Cloudflare Pages production origin before allowing its readiness check.
4. Bootstrap once with the image's `python -m hosted.bootstrap` entry point in an isolated job or approved administrator environment. Do not run it during container initialization. Verify tables, runtime grants, TLS hostname and the private schema's absence from the Supabase Data API. Keep database credentials out of command arguments.
5. Provide script output equivalent to the following **illustrative** deployment shape. Confirm flags against installed gcloud. Only run after the operator gates in M6. Use one service per mode, with a separate nonsecret environment file and secret references. Each secret reference variable must resolve to a secret name with a pinned numeric version, such as `pursuit-email-db:3`. Keep the secret contents out of the command and YAML.

```sh
gcloud run deploy "$SERVICE" \
  --project "$PROJECT" --region "$REGION" --image "$IMAGE_BY_DIGEST" \
  --service-account "$RUNTIME_IDENTITY" --port 8080 \
  --cpu 1 --memory 512Mi --concurrency 4 --timeout 120s \
  --min 0 --max 2 --cpu-throttling \
  --env-vars-file "$REVIEWED_NONSECRET_YAML" \
  --set-secrets "DATABASE_URL=$DB_REF,SUPABASE_PUBLISHABLE_KEY=$SUPA_REF,HOSTED_COOKIE_KEY=$COOKIE_REF" \
  --no-allow-unauthenticated
```

For the initial private rollout only, use an authenticated infrastructure smoke check before granting public invocation. Verify the public endpoint independently after opening it. For later releases of an already-public service, preserve service IAM, deploy with no traffic, and promote the exact revision through controlled traffic changes. Do not reapply an initial private IAM policy to the live service. Test that a valid Pursuit Kit bearer token reaches MCP and that a bad one returns the application challenge. Verify Cloud Run has not intercepted the client request with an IAM login or stripped the Authorization header. Cloud Run's startup probe and an IAM-authenticated infrastructure check cannot prove a public client can complete OAuth.

**Privacy and cost controls**

- Uvicorn `--no-access-log` does not control managed request logs. Before real users, inspect Cloud Run request logging, sink exclusions, error reporting, platform access and retention. URLs may contain OAuth codes, handles, reset tickets and five-minute download capabilities. Exclude sensitive request logs from applicable sinks before storage, including exported sinks. If policy cannot tolerate provider collection, stop and redesign before launch. A sink exclusion does not prevent initial provider processing.
- Use allowlisted structured events only. Store operation name, status class, latency bucket, revision and random correlation ID. No full paths, queries, cookies, Authorization headers, form fields, profile data, email, provider responses, proposal text, raw exception dumps or user identifiers. Check HTTPX, MCP and framework loggers. Test with synthetic canary strings across success, timeout and error paths.
- Measure readiness traffic, auth failures, throttles, p95 latency, 5xx, database connection pressure, memory, SMTP volume and billing. Rate-limit signup, resend, recovery and registration at supported shared enforcement points. In-memory limits are insufficient across replicas. Keep anonymous GETs cheap. No surprise paid WAF, load balancer, NAT or scheduled traffic.
- Keep the existing CI check names in `.github/workflows/ci.yml`. Add deterministic guide build, HTML link and header checks, configuration tests, and an image smoke job if CI budget permits. Use synthetic credentials and a temporary PostgreSQL service, no production secrets. Keep cold-start measurements outside the blocking unit suite. Preserve existing acceptance tests.

### M6 — Pilot email signup on an isolated deployment

**Operator gate** · Confirm track, billing exposure, project and region, available Supabase slot, SMTP sender, test inboxes, release SHA and authorization for public exposure. Use the approved default branch release. Keep any private owner and Google deployments untouched.

1. Prepare the guide build with only verified destinations. Reserve P and E. Configure the isolated email project and exact return paths as in [deployment](../deployment.md#public-with-email). Keep signup disabled during setup. Do not run `private-signup.sql` or remove a private project's registration trigger. Confirm a dedicated provisioning role and a less privileged runtime login.
2. Verify asymmetric JWT signing, confirmed email, password policy, TOTP enrollment and challenge, disabled anonymous sign-in and manual linking. Use the Supabase **session** pooler and verified TLS. Configure SMTP inside Supabase, with a verified sender and low initial limits. Enable recovery only after testing the exact callback and revocation path.
3. Complete private bootstrap, deploy, check health and scan synthetic logs. Make the service publicly reachable only with approval. Test unauthenticated discovery and MCP challenge first. Verify registration stays disabled until the operator enables it for the pilot. A missing listing on Pages is not an access control.
4. Enable signup. With permission, use two controlled inboxes at different domains. Test a new connection from Codex, Claude Code and OpenCode, then a second client on the same account. Verify email link, authenticator, explicit consent, `open_workspace`, distinct client grants and account boundaries. Test the Mac dialog on an actual Mac, including Keychain, separately from the hosted browser flow. Do not copy confirmation links into chat.
5. Save a synthetic profile, compare sources, submit a cited draft, reject an unsupported number, review, approve and inspect actual Word and PDF files. Confirm the second account cannot access the first user's profile, draft or grant. An issued download URL is a short-lived bearer capability, so test its expiry and revocation separately from authenticated owner checks.
6. Test reconnect, browser refresh, OTP expiry, account recovery if enabled, client denial and disconnect. Simulate more than one instance by sending sequential requests through separate app processes sharing only DB and secrets. Compare direct MCP cold startup with guided startup. Do not launch to general users until the gates below pass.
7. Publish E on Pages only after validating all endpoints and signed-out flows. Keep G on the existing Render service until M7. An email pilot can roll back independently by removing E from the guide, disabling new signups, returning traffic to the previous working revision or suspending the new service. Preserve the project and data.

### M7 — Migrate the existing Google workspace without losing resumes

Moving from an `onrender.com` hostname to `run.app` changes the OAuth issuer and MCP resource. DNS cannot move a provider-owned hostname. Plan a brief maintenance window and an explicit reconnect. If a stable custom domain is already in use, first evaluate retaining that exact origin and its certificate. Verify feasibility, cost and rollback separately.

**Critical database boundary** · `Grant` in `hosted/store.py` stores token digests, owner, client ID and expiry. It has no issuer column. `WorkspaceOAuth.lookup_access` reports the running service's resource for a recovered grant. A new cookie key alone cannot isolate OAuth grants. Never let two independent public issuers read the same live authorization tables. Do not rely on changing the Codex callback alone.

**Preferred first release** · Use a single active issuer and an operator-approved invalidation of old connector state. Preserve the existing Google Supabase Auth project, `pk_accounts`, `pk_runs`, review history, user UUIDs and all unrelated tables. The email pilot stays independent.

| Step | Action | Verify before continuing |
| --- | --- | --- |
| Prepare | Test the Google build with synthetic data in an isolated test environment. Record old image, config references, redirect allowlist, release and aggregate counts. Verify a restorable backup in an authorized secure location. | Existing Google login rules, DCR and exports work. No staging process points at production. |
| Freeze | Warn users that reconnect is required. Remove the old join link temporarily, stop Render auto-deploy and suspend or block old API traffic. Wait for requests to drain. | Old host cannot issue, exchange or refresh credentials. Removing a link alone is insufficient. |
| Isolate | With explicit approval, invalidate stale OAuth state under a maintenance lock in one transaction. Dry-run counts first. Target only `pursuit_private.pk_oauth_authorizations`, then `pk_oauth_grants`, then `pk_oauth_clients` after checking foreign keys. Never cascade. Abort on unexpected schema or row-count changes. | Old pending requests, codes and grants no longer work. Account and resume counts and ownership are unchanged. |
| Switch | Use the same Google Supabase project, change Site URL and allowed app callback to G, set a new per-origin cookie key, set `PUBLIC_URL=G`, enable only Google public mode, release the tested image and open traffic. | Correct issuer, resource and redirects. No old-host requests. New browser login and client consent succeed. |
| Reconnect | Update the guide, backend-generated plugin archives and published examples. Remove the previous client entry or grant and authenticate against G. Test each client with `open_workspace`. | Existing user sees the same approved revision and notes. No auto-linking or duplicate accounts. |
| Observe | Monitor errors, latency, login completion, quota use, isolated accounts and download behavior for a proposed 48 hours. Retain the old service in suspended state during rollback coverage. | Operator signs off before any decommission. |

If grant invalidation or downtime is unacceptable, stop before the freeze. Design an additive issuer-scoped authorization schema with backfill, issuer-bound lookup and revocation for clients, pending requests, grants and download validation **on both backends**. Test cross-issuer rejection before overlap. This is a separate change from the default plan.

**Rollback**

- For a regression on the same origin, direct traffic to the known-good revision with its compatible pinned secrets. Check the intended service and revision before running the example below.

```sh
gcloud run services update-traffic "$SERVICE" --project "$PROJECT" \
  --region "$REGION" --to-revisions "$PREVIOUS_REVISION=100"
```

- For a failed hostname move, block the new host first, drain traffic, repeat the approved connector-state isolation for the abandoned issuer, restore the old Site URL and redirects, and reopen only the original host. Restore guide links, reconnect and verify a known profile and approved resume. Never restore previously revoked tokens. Never overwrite newer career data with a pre-cutover backup.
- Stop immediately for any cross-account exposure, unexpected authorization, sensitive logging, data mismatch, broken callback or unexplained spending. Roll back for repeated client timeouts or readiness failures after checking Supabase health. Preserve sanitized evidence for diagnosis.
- No HTTP redirect from old `/mcp`, `/token`, auth callbacks or signed downloads to a new origin. Old clients must be reconfigured. Codex callback IDs depend on the exact resource URL. The Mac vault service name includes the origin. Update `scripts/harness.env.example` instructions and reinstall affected harness registrations explicitly. Public Google clients use direct OAuth.

## 4. Verification contract

These are proposed release targets, not measured performance claims. Confirm them against the current service in M0. Compare like-for-like regions, client versions and network conditions. Save counts alongside percentiles and separate cold from warm samples. With fewer than 20 cold samples, report individual timings and the maximum instead of declaring a reliable p95. Collect from approved staging exercises or actual starts, never a keep-alive schedule.

**Decision after the email pilot** · If the guide loads quickly but direct MCP misses the client timeout, keep the current Google service in place. Measure the split between container launch, Python imports, database connection and OAuth discovery. Fix the slowest part first and repeat the direct test. Do not mark the migration successful solely because a warmed browser flow works.

| Check | Target or assertion |
| --- | --- |
| Static setup | Connection instructions usable within 2 seconds in at least 19 of 20 controlled mobile-network runs, even with the API offline |
| Direct cold start | First useful discovery response or MCP 401 within 10 seconds at p95 and inside the shortest measured client timeout. Count all timeouts as failures. |
| Warm path | Discovery and readiness p95 under 1 second from the chosen test region, over at least 50 samples |
| Authentication | One fewer internal 303 for a signed-out connection with inline login on. Zero Render pages on track B. Zero browser prompts with a valid grant. |
| Grant behavior | One-use pending request and code, no permission escalation on refresh, old grant rejected after rotation or disconnect, accidental duplicate consent denied |
| Isolation | Two owners, multiple clients, two origins, explicit permission off and on. No cross-workspace reads or writes. |
| Exports | Same approved revision in PDF and DOCX. Correct page breaks, links and fonts. Download expires within five minutes or sooner on grant expiry or revocation. |
| Reliability | Two app processes, cold first request, unavailable DB, missing schema, stale tabs, expired links and rate limits have actionable outcomes without leaked secrets |
| Cost | Measured request and resource totals extrapolated to monthly use. Record free allowances, margin, operator alert thresholds and shutdown owner. No claim of guaranteed free Cloud Run. |

### Local test commands

Run from the repository root. Reuse an existing suitable environment. Use the repository's supported Python version and test scripts if they have changed.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-hosted.txt -r requirements-test.txt -r requirements-dev.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/check_docs.py
.venv/bin/python -m unittest discover -s tests/unit
.venv/bin/python -m unittest discover -s tests/hosted
.venv/bin/python -m unittest discover -s tests -t .
.venv/bin/python -m scripts.acceptance sanity
.venv/bin/pre-commit run --all-files
git diff --check
```

Use `requirements-harness.txt` for the offscreen desktop tests. Report skips, including missing Mac Keychain coverage. For the combined suite keep `-t .` so the test package does not shadow the application package. Add tested commands for the new guide build, disposable PostgreSQL, container smoke and deployment dry run as those targets are implemented. Inspect any changes produced by hooks.

### Release smoke checks

1. Verify the external `/health` and `/ready` JSON and no-store policy. Repeat readiness from the production Pages origin and an unlisted origin. Only the former may read it in browser JavaScript.
2. Check `/.well-known/oauth-authorization-server`, `/.well-known/oauth-protected-resource` and `/.well-known/oauth-protected-resource/mcp`. The issuer, resource, registration, authorization and token endpoints must match the chosen origin. Validate the challenge on an unauthenticated valid MCP POST, not a GET that might return 405.
3. Start from an actual client without opening Pages. Then repeat through the guide. Record first and returning connection timing and every provider-owned screen. Verify the client sees the intended host, label and inference source. Inspect all three Google plugin ZIPs for stale URLs. No signed links in logs or screenshots.
4. Update `README.md`, `docs/README.md`, `docs/ai-clients.md`, `docs/desktop-onboarding.md`, `docs/deployment.md`, `docs/reference.md`, `docs/sign-in-flows.md`, `docs/testing.md`, `docs/roadmap.md` and applicable examples as each change ships. Document pending URLs as placeholders. Switch public links only after live verification. Recheck `static/connect.html`, `hosted/plugins.py`, `opencode.remote.example.json` and the Render Blueprints. Keep the local and paid paths intact.

## 5. Start implementation from OpenCode Go or Claude Code

The coding agent works on the Git repository. It does not need Pursuit Kit MCP access, a live resume, or a key in Pursuit Kit's Settings. OpenCode Go is a model provider in the OpenCode client. The subscription and cloud hosting charges are separate.

### Get the plan and prompts

The plan and all five prompts are checked into the repository. From a clean checkout on macOS or Linux, start a feature branch from the latest main.

```sh
git switch main
git pull --ff-only origin main
git switch -c feat/cloud-run-onboarding
```

For a fresh checkout, first run `git clone https://github.com/KshitijV97/pursuit-kit.git` and `cd pursuit-kit`. For later sessions stay on the implementation branch so OpenCode can see the prior work.

### Run with DeepSeek V4.1 Flash 1214

Install the [OpenCode CLI](https://opencode.ai/docs/cli/) if needed. Connect the [OpenCode Go provider](https://opencode.ai/docs/console/go/) once through its login prompt. Keep credentials out of chat, shell history and the repository.

```sh
opencode auth login --provider opencode-go
opencode models opencode-go --refresh --verbose
```

The [OpenCode Go catalog](https://github.com/anomalyco/models.dev/blob/dev/providers/opencode-go/models/deepseek-v4.1-flash.toml) maps `opencode-go/deepseek-v4.1-flash` to `deepseek/deepseek-v4.1-flash-1214` at the time of writing. The Go ID is a rolling alias. The offline catalog bundled with OpenCode 1.19.6 still showed 1017. Check the refreshed entry before starting. If it lists a different build or you need a fixed 1214 guarantee, confirm availability with the provider first. Appending `-1214` to the Go ID invents a different model name.

Launch the interactive Build agent from the repository root. This starts the baseline and database startup work in M0 and M1.

```sh
PROMPT=docs/plans/cloud-run-prompts/01.txt
test -s "$PROMPT" && opencode --agent build --model opencode-go/deepseek-v4.1-flash \
  --prompt "$(cat "$PROMPT")"
```

If the prompt opens in the editor, press Enter to submit it. Keep normal permission prompts enabled. For terminal run mode, use `opencode run --agent build --model opencode-go/deepseek-v4.1-flash "$(cat "$PROMPT")"` instead. Run only one of these commands per session. For older clients without `--prompt`, open `opencode`, select the Go model via `/models`, choose Build and paste the contents of the prompt file.

After each review, rerun the launch block with the next numbered file. The agent records progress in `docs/plans/cloud-run-progress.md`. Sessions 1–5 cover local work through M5 and prepare the deployment runbooks. Cloud changes, email sends, billing and publishing require separate approval.

**Claude Code** · Run `claude` in the same checkout, use `/model` to choose an available Sonnet model, then paste the same numbered prompt. Confirm the exact release in the client if 5.6 is required. Run one implementation agent at a time.

### Implementation brief

> Read AGENTS.md, docs/handoff.md and docs/plans/cloud-run-migration.md. Check git status, recent commits and the diff from origin/main. Read docs/plans/cloud-run-progress.md if present. Work on the requested stages only, defaulting to M0 and M1. Implement the changes in this checkout and run the corresponding tests. Preserve existing Google, email, private, paid, desktop and local behavior. Use only synthetic data. Do not read private profiles, environment files, keys, clipboard or Keychain. Never send credentials to the model. Do not provision, deploy, change production, spend money, send email, push or merge. Save progress and evidence, including failed or skipped tests, in docs/plans/cloud-run-progress.md. Report changed files, risks and the next incomplete stage. Stop at the requested review boundary.

### Resume after review

Use a fresh session for each row if context becomes long. Verify tests and review the diff before continuing.

| Session | Prompt to append to the brief |
| --- | --- |
| [01.txt](cloud-run-prompts/01.txt) | Implement M0 and M1. Preserve the Render auto-bootstrap default. Prove verify mode performs no DDL. |
| [02.txt](cloud-run-prompts/02.txt) | Implement M2 and M3. Build the image and guide and test the guide with an unavailable backend. |
| [03.txt](cloud-run-prompts/03.txt) | Implement M4a and M4b behind the flag. Run the full hosted and desktop test matrix. Leave M4c deferred. |
| [04.txt](cloud-run-prompts/04.txt) | Implement M5 and write operator runbooks for M6 and M7. Run all local checks. Show the dry-run output without contacting cloud providers. |
| [05.txt](cloud-run-prompts/05.txt) | Review the complete diff against origin/main. Verify issuer isolation, logs, costs, fallback and rollback. Fix local regressions, rerun checks and list the exact permissions or inputs needed for staging. |

**Single-session alternative** · Use the implementation brief above and replace its stage selection with “Implement M0 through M5 in order, including M4a and M4b. Skip M4c. Save progress after each stage. Write the M6 and M7 operator runbooks and stop before any live action.” Treat a blocked live check as pending while completing independent local work.
