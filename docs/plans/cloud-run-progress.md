# Cloud Run migration progress

Short, secret-free implementation log. Separate **implemented locally**,
**verified in staging** and **live**. Nothing in this file claims a live result.

Branch: `feat/cloud-run-onboarding` from `main` at `dc3a966`.
Environment: local macOS, Python 3.12.4, synthetic data only.

## Status

| Stage | Local implementation | Staging | Live | Next action |
| --- | --- | --- | --- | --- |
| M0 | Complete | Not started | Pending operator access | Live baseline when an operator approves a test origin |
| M1 | Complete | Not started | Not started | Container build (M2) |
| M2 | Complete | Not started | Not started | Static guide (M3) |
| M3 | Complete | Not started | Not started | M4a/M4b flows |
| M4a | Complete | Not started | Not started | Flag default false; verify staging before turning on |
| M4b | Complete | Not started | Not started | Staging verification |
| M4c | Deferred | — | — | Follow-up only |
| M5 | Not started | Not started | Not started | Deployment assets and CI |
| M6 | Runbook pending | Not started | Not started | Operator provisioning |
| M7 | Runbook pending | Not started | Not started | Google cutover |

## M0 — Baseline and contracts

### Baseline before edits

- `.venv/bin/python scripts/check_docs.py`: all relative links resolve.
- `.venv/bin/python -m unittest discover -s tests/unit`: 62 tests passed.
- `.venv/bin/python -m unittest discover -s tests -t .`: 144 tests passed, no
  pre-existing failures or skips in this environment (`PySide6` and `qrcode`
  are installed for the offscreen desktop tests).
- Local tools: Docker 27.5.1 available. Host PostgreSQL binaries are absent;
  PostgreSQL integration checks use an ephemeral container where available.

### Captured contracts (implemented locally)

- Signed-out email path: `/authorize` (302) → `/connect/client?request=…`
  (303) → `/sign-in?connect=…` (200). After credentials `/authenticator`
  (303 to consent after TOTP). Deny returns `access_denied` with no profile or
  grant. Allow issues a one-use authorization code; `/token` stores one grant
  tied to the owner and registered client. Career editing is off by default.
- Signed-out Google path adds `/auth/google` (303 to Supabase) and
  `/auth/google/callback` (303 to consent). First consent for an empty profile
  shows the optional profile fieldset; tools permission is stored only when
  chosen.
- Signed-out private path: `/connect/client` (303) → `/sign-in?connect=…` (200);
  after password and TOTP returns to the pending consent request.
- Mounted FastMCP routes exist for OAuth metadata, protected-resource
  metadata (both paths), `/register`, `/authorize`, `/token`, `/revoke` and
  `/mcp`; an unauthenticated MCP POST returns 401 with the resource-metadata
  challenge.

### Changes

- `scripts/measure_onboarding.py`: one logical attempt per invocation, explicit
  `--origin`, `--scenario` and `--output`, localhost default, exact opt-in
  `--allow-remote` for HTTPS test origins. Records fixed response classes,
  monotonic elapsed milliseconds and separate timing marks. The `oauth`
  scenario records human-timed marks and counts only; it makes no network
  requests. No HAR, URLs with queries, headers, payloads or screenshots are
  written.
- `tests/unit/test_measure_onboarding.py`: 10 tests for validation, single
  attempt, redirect handling, Render-style 200 HTML as invalid, challenge,
  discovery, guide marker, manual OAuth marks and failure sanitization.
- `tests/hosted/test_onboarding_baseline.py`: 6 tests freezing the existing
  email, Google, private and mounted-route contracts.

### Verification

- `.venv/bin/python -m unittest tests.unit.test_measure_onboarding`: 10 passed.
- `.venv/bin/python -m unittest tests.hosted.test_onboarding_baseline`: 6 passed.
- `.venv/bin/python -m unittest discover -s tests -t .`: ran after M1 and
  recorded there for the combined tree.

### Skipped or pending

- A live baseline against Render, Cloudflare or a real Supabase project is
  pending operator access. Use `measure_onboarding.py` with an explicit
  `--allow-remote` entry once an operator approves the test origin.
- Real OAuth timing requires a human browser; only fixed marks are recorded.

## M1 — Readiness, startup and database bootstrap

### Changes

- `hosted/config.py`: validated `SCHEMA_MODE` (`auto` default, `verify`),
  optional `GUIDE_ORIGIN` (exact HTTPS origin, localhost allowed for tests),
  and bounded pool settings `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`,
  `DB_POOL_TIMEOUT`, `DB_CONNECT_TIMEOUT`. Existing Render/test defaults stay
  `auto`, `3`, `2`, `30`, `0`.
- `hosted/store.py`: separated engine creation (`build_engine`) from session
  creation and schema setup. Keeps `StaticPool` for in-memory SQLite, pre-ping,
  pooler CA and `sslmode=verify-full`; pool/connect bounds are applied to
  PostgreSQL and file-backed pools. Loopback test databases may opt into
  `sslmode=disable` explicitly in the URL. `verify` mode performs no DDL.
- `hosted/bootstrap.py`: explicit `python -m hosted.bootstrap` command creates
  the private schema, revokes public access, creates missing tables, optionally
  grants a bounded runtime role, and verifies the required table/column shape.
  `--verify-only` checks without creating. Failure output stays generic.
- `hosted/web.py`: added `GET /healthz` and `GET /readyz` before the FastMCP
  mount with `no-store`, generic 503 and `Retry-After: 5`. Readiness uses a
  bounded off-loop thread probe, cached success, bounded failure backoff and
  coalesced concurrent probes. `ReadinessGate` blocks DB-dependent traffic with
  a generic 503 while leaving `/healthz`, `/readyz` and static assets open.
  `/readyz` emits exact-origin CORS only for configured `GUIDE_ORIGIN`.
  Application-owned engines dispose on shutdown; supplied session factories
  are left alone.
- `hosted.env.example` and `docs/reference.md`: documented the new settings,
  routes and bootstrap command.

### Verification

- `.venv/bin/python -m unittest tests.hosted.test_runtime`: 12 passed,
  1 skipped (Postgres opt-in). With an ephemeral Docker Postgres 16 database
  (`POSTGRES_TEST_URL=postgresql://postgres:synthetic@127.0.0.1:<port>/pursuit_test?sslmode=disable`),
  `tests.hosted.test_runtime.PostgresRuntime` passed: runtime role had no CREATE
  schema privilege, verify mode created nothing, bootstrap granted bounded
  grants, readiness recovered to 200, and runtime DDL was refused.
- `.venv/bin/python -m unittest discover -s tests -t .`: 173 passed,
  1 skipped (Postgres opt-in without env).
- Existing Google, email, private, paid, desktop and local suites remain green.

### Skipped or pending

- A production-like Supabase connection with verified TLS and session pooler
  is not exercised locally. The loopback Postgres check uses explicit
  `sslmode=disable`; production pooler trust is covered by the TLS unit test.
- Real Cloud Run health probes and startup timing remain M2/M6 staging work.
- M4c stays deferred.

## M2 — Deployable container

### Changes

- `Dockerfile`: pinned `python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2`,
  installs only `requirements-hosted.txt` (which includes MCP and core
  requirements), explicit COPY inputs, non-root UID/GID `10001`, no bytecode
  writes, unbuffered output and the provided exec-form CMD with `$PORT`.
- `.dockerignore`: denies the checkout by default, allowlists only runtime
  files, and explicitly excludes `.git`, `.env*`, `.pursuit-kit`, `.venv`,
  personal notes, tests, docs, desktop and local SQL.
- `scripts/smoke_container.py`: runs the image read-only with a tmpfs `/tmp`
  and a changed port; checks health, readiness, sign-in HTML, CSS, both
  protected-resource discovery paths, authorization-server discovery, an
  unauthenticated MCP 401 challenge, ZIP plugins in Google mode, in-image
  ReportLab Vera PDF and DOCX generation, clean SIGTERM exit, missing
  configuration and missing TLS material failing closed without printing
  secret values.
- `tests/unit/test_container_assets.py`: 3 static checks for Dockerfile,
  dockerignore and smoke-script safeguards.
- `tests/hosted/test_runtime.py`: added proxy-header spoof checks — forwarded
  host/proto cannot change issuer, metadata endpoints or Google redirect;
  untrusted Host remains 400.

### Measurements (local arm64 Mac, emulated linux/amd64 image)

- Cold imports in the local venv: `hosted.web` 697.8 ms, `hosted.layout`
  97.1 ms, `hosted.exports` 385.7 ms, `resume_docx` 63.3 ms. First synthetic
  layout + PDF + DOCX was 99.1 ms with peak RSS 50.5 MB. Imports were not moved
  lazily because startup cost is modest and moving ReportLab/DOCX registration
  would add concurrent-first-export risk.
- Image size: 261.6 MiB. Image files under `/app` are only the allowlisted
  runtime files (verified with `find` inside the image).
- Idle container RSS (Google mode, SQLite smoke): 92.74 MiB.
- In-container export child peak RSS: 61,844 KB (about 60.4 MiB), 172.9 ms
  total for first synthetic PDF and DOCX.

### Verification

- `docker build --platform linux/amd64 -t pursuit-kit:local .`: passed.
- `.venv/bin/python scripts/smoke_container.py --image pursuit-kit:local`:
  all checks passed, including clean exit code 0 on SIGTERM after TERM.
- `.venv/bin/python -m unittest tests.unit.test_container_assets`: 3 passed.
- `.venv/bin/python -m unittest tests.hosted.test_runtime`: passed (Postgres
  opt-in skipped without env).

### Skipped or pending

- No container was pushed or run on Cloud Run. Registry login, digest pinning
  on push and staging cold-start totals remain M6.
- Apple Silicon used emulation for the amd64 image; timing shows smoke
  correctness only, not production cold-start numbers.

## M3 — Static connection guide

### Changes

- `guide/index.html`, `guide/404.html`, `guide/styles.css`, `guide/connect.js`
  and `guide/_headers`: static, JS-optional setup guide with workspace radio
  selection, host labels, exact `/mcp` address, copy buttons, Codex/Claude
  Code/OpenCode/Antigravity/Claude.ai/ChatGPT/Gemini instructions, permissions,
  troubleshooting and local option. Email workspaces show fixed callback ports,
  Mac harness lines (when the auth origin is supplied) and no plugin links.
  Google workspaces show plugin links and no harness section.
- `scripts/build_guide.py`: validates reviewed HTTPS provider hosts (or explicit
  loopback fixture mode), rejects credentials, paths, queries, fragments and
  non-fixture ports, validates distinct callback ports, emits only enabled
  workspaces in HTML, `config.js` and CSP `connect-src`. Content-hashed CSS/JS
  are immutable; HTML, 404 and `config.js` revalidate. Generated files only;
  stale generated files are removed.
- `connect.js`: waits for selection or Connect, issues one plain GET to
  `/readyz` with `credentials: "omit"`, `referrerPolicy: "no-referrer"`,
  `cache: "no-store"` and manual redirect handling. Validates 200, exact JSON
  content type and `{"status":"ready"}`. Shows starting hint after 2 seconds,
  allows three attempts inside a shared 75-second deadline with backoff/jitter,
  respects a shorter `Retry-After` and stops for a longer one, classifies
  redirects/invalid JSON/nontransient 4xx as unavailable, cancels on workspace
  switch, deduplicates clicks and never polls after completion.
- `hosted/web.py`: `/readyz` now exposes `Retry-After` via
  `Access-Control-Expose-Headers: Retry-After` only for the exact configured
  guide origin, so the guide can respect it cross-origin. Updated
  `docs/reference.md` and `docs/deployment.md`.
- `tests/unit/test_guide_build.py`: 9 tests for validation, escaping, enabled
  workspace filtering, CSP/header policy, fixed callbacks, harness/plugin
  separation, output cleanup and fixture gating.
- `tests/integration/test_guide.py`: 6 tests serving generated files over HTTP
  with `_headers` applied: production headers checked over HTTP, JS-disabled
  rendering with no backend, 375/768/1440 layouts, no requests before
  selection, success/503/invalid JSON/Render HTML/redirect/404/long
  `Retry-After` cases, manual retry, 2-second hint, click deduplication,
  switch cancellation, keyboard, clipboard denial and reduced motion.

### Verification

- `.venv/bin/python -m unittest tests.unit.test_guide_build`: 9 passed.
- `.venv/bin/python -m unittest tests.integration.test_guide`: 6 passed.
- OpenCode CLI checked locally: `opencode v2.3.2` supports
  `opencode mcp add --global <name> --url <url>` and
  `opencode mcp auth <name>`. Email instructions pin the fixed callback in
  configuration instead of using a random-port command.

### Skipped or pending

- Cloudflare Pages hosting, `_headers` processing at a real Pages edge and
  live HTTPS origins remain M6/M7 operator work. Tests apply the generated
  `_headers` file over HTTP locally.

## M4a / M4b — Sign-in and consent flow

### Changes

- `hosted/config.py`, `hosted.env.example`: added validated
  `INLINE_CONNECT_LOGIN` defaulting to `false`.
- `hosted/web.py` M4a: extracted `begin_sign_in(handle)` from the `/sign-in`
  GET branch, validates pending requests, issues a fresh CSRF token and sets
  the sealed handle cookie. With the flag on, unsigned `/connect/client` GET
  renders the sign-in page directly (one fewer 303); with it off, existing
  redirect assertions remain. All forms keep their original actions (`/sign-in`,
  `/sign-up`, `/reset-password`, `/authenticator`, `/connect/client`).
  Email sign-in with the flag on and open signup also renders a separate
  create-account form on the same screen with the same CSRF context. Login
  errors rewrite the sealed cookie preserving CSRF/handle. Signup, recovery
  links and recovery callbacks carry or explicitly keep the pending handle;
  successful recovery returns to `/sign-in?connect=…` only when the pending
  request is still valid, otherwise `/sign-in`. Expired pending requests after
  successful login offer a fresh client authorization without restarting
  signup. Sign-out continues to clear the cookie.
- `hosted/web.py` M4b: empty `PURSUIT_PUBLIC_SIGNUP` accounts now get the same
  optional first-profile setup at consent after MFA on both GET and POST.
  Denial creates no profile; consent without profile fields stays allowed;
  career editing remains off unless chosen; existing profile data is never
  overwritten (`WorkspaceOAuth.consent(initial_profile=...)` checks the locked
  account and returns the profile-changed error, preserving both profile and
  pending request).
- `desktop/account.py` and `desktop/wizard.py`: added one-budget readiness
  probe (`wait_until_ready`, safe GET `/readyz` only, exact ready JSON,
  old-server 404/405 fall back to interactive login). The wizard runs the probe
  off the Qt UI thread and shows a cancellable "Connecting to your workspace"
  dialog only when the probe takes longer than 200 ms. The 90-second timeout is
  one total deadline: each attempt's timeout and backoff are clipped to the
  remaining budget. Cancel stops waiting and raises `Cancelled`. Keychain
  service/client binding is unchanged (`Pursuit Kit harness <origin>`, client).
- `docs/sign-in-flows.md`, `docs/reference.md`, `docs/desktop-onboarding.md`:
  documented the flag, first-consent setup for public email, recovery handle
  behavior and the cancellable desktop wait.

### Verification

- `.venv/bin/python -m unittest` across `test_codex_signup.py`,
  `test_public_signup.py`, `test_public_google.py`, `test_desktop.py`,
  `test_desktop_ui.py`, `test_paid_workspace.py`, `test_local_mcp.py`,
  `test_runtime.py`, `test_onboarding_baseline.py` and new UI/cancel tests:
  passing (1 Postgres opt-in skip without env).
- Both flag states are covered in `test_codex_signup.py`,
  `test_public_signup.py` and `test_public_google.py`.
- Tests assert no verifier, callback code or token is echoed; other-browser
  email confirmation resumes through sign-in; expired pending after login
  offers fresh authorization; replayed code and wrong PKCE verifier are
  rejected; abandoned first handle is replaced by the newest handle; public
  email first consent saves optional profile with career editing off by
  default and no overwrite; desktop probe runs off the UI thread, cancels, and
  shares one total budget; returning clients reach MCP with a valid grant and
  no browser cookies; refresh rotation keeps scopes and rejects reuse.

### Deferred

- **M4c email OTP experiment is deferred** as instructed. The link-based flow
  remains for migration.

### Skipped or pending

- `INLINE_CONNECT_LOGIN` stays false until staging tests the new deployments.
- Recording the real Mac Keychain prompt and live SMS/email delivery needs an
  operator Mac and accounts.

## M5 — Deployment assets and CI

Pending.

## M6 / M7 — Operator runbooks

Pending.
