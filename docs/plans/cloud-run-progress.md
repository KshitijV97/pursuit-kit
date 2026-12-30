# Cloud Run migration progress

Short, secret-free implementation log. Separate **implemented locally**,
**verified in staging** and **live**. Nothing in this file claims a live result.

Branch: `feat/cloud-run-onboarding` from `main` at `dc3a966`.
Environment: local macOS, Python 3.12.4, synthetic data only.

## Status

| Stage | Local implementation | Staging | Live | Next action |
| --- | --- | --- | --- | --- |
| M0 | In progress | Not started | Pending operator access | Record and commit baseline |
| M1 | Not started | Not started | Not started | Implement readiness and bootstrap |
| M2 | Not started | Not started | Not started | Container build |
| M3 | Not started | Not started | Not started | Static guide |
| M4a | Not started | Not started | Not started | Inline sign-in behind flag |
| M4b | Not started | Not started | Not started | Email profile at consent, desktop status |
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

Pending.

## M2 — Deployable container

Pending.

## M3 — Static connection guide

Pending.

## M4a / M4b — Sign-in and consent flow

Pending. M4c is deferred as requested.

## M5 — Deployment assets and CI

Pending.

## M6 / M7 — Operator runbooks

Pending.
