# Reference

Exact names, limits and settings. For the ideas behind them, read the [architecture](architecture.md).

**Jump to:** [Code map](#code-map) · [MCP tools](#mcp-tools) · [Drafting and approval](#hosted-drafting-and-approval) · [Limits](#limits) · [Storage](#storage) · [Routes](#http-routes) · [Settings](#hosted-settings)

## Code map

| Area | Files |
| --- | --- |
| **Shared rules** | [`career.py`](../career.py) compares sources and saves decisions. [`job_match.py`](../job_match.py) reads postings and ranks evidence. [`resume_docx.py`](../resume_docx.py) writes Word files. |
| **Local app** | [`app.py`](../app.py) holds the server, file storage, OpenCode Go calls and citation checks. |
| **MCP** | [`chat_tools.py`](../chat_tools.py) defines the tools. [`local_mcp.py`](../local_mcp.py) connects them to the local app. |
| **Hosted web** | [`hosted/web.py`](../hosted/web.py) has the routes, pages and MCP endpoint. [`hosted/config.py`](../hosted/config.py) checks settings and return addresses. |
| **Hosted accounts** | [`hosted/identity.py`](../hosted/identity.py) talks to Supabase. [`hosted/connector.py`](../hosted/connector.py) issues client grants. [`hosted/passwords.py`](../hosted/passwords.py) has the password rules. |
| **Hosted resumes** | [`hosted/resumes.py`](../hosted/resumes.py), [`hosted/drafting.py`](../hosted/drafting.py), [`hosted/layout.py`](../hosted/layout.py) and [`hosted/exports.py`](../hosted/exports.py) |
| **Hosted data** | [`hosted/store.py`](../hosted/store.py) defines the tables and engine pool. [`hosted/bootstrap.py`](../hosted/bootstrap.py) provisions and verifies the schema. [`hosted/private-signup.sql`](../hosted/private-signup.sql) limits private signup. |
| **Hosted extras** | [`hosted/billing.py`](../hosted/billing.py) runs Stripe test mode. [`hosted/plugins.py`](../hosted/plugins.py) builds the client packages. [`hosted/logs.py`](../hosted/logs.py) emits allowlisted structured events and strips exception text from server errors. [`Dockerfile`](../Dockerfile) and [`scripts/smoke_container.py`](../scripts/smoke_container.py) package and smoke-check the runtime image. |
| **Release tools** | [`deploy/cloud-run/`](../deploy/cloud-run/README.md) has dry-run-first preflight, build, bootstrap, release, smoke and rollback scripts, OpenTofu [`infra/`](../deploy/cloud-run/infra/main.tf) for the Google Cloud resources, and M6/M7 runbooks. |
| **Mac harness** | [`desktop/`](../desktop) and [`harness_mcp.py`](../harness_mcp.py) |
| **Browser pages** | [`static/`](../static) and the static setup guide in [`guide/`](../guide), built by [`scripts/build_guide.py`](../scripts/build_guide.py) |
| **Scripts** | [`scripts/acceptance.py`](../scripts/acceptance.py), [`scripts/project_status.py`](../scripts/project_status.py), [`scripts/check_docs.py`](../scripts/check_docs.py), [`scripts/harness.py`](../scripts/harness.py), [`scripts/measure_onboarding.py`](../scripts/measure_onboarding.py), [`scripts/build_guide.py`](../scripts/build_guide.py) and [`scripts/install-harness.sh`](../scripts/install-harness.sh) |

## MCP tools

The local connection offers the first seven tools. The hosted service offers all twelve. The Mac harness adds `start_onboarding` and `onboarding_status`.

| Tool | What it does | Local | Hosted |
| --- | --- | :---: | :---: |
| `open_workspace` | Returns the workspace link and client name | ✓ | ✓ |
| `review_career` | Lists facts, sources, open questions and the current revision | ✓ | ✓ * |
| `import_career` | Adds or replaces a Resume, LinkedIn or Note excerpt | ✓ | ✓ * |
| `compare_career` | Pairs two differently worded claims about the same fact | ✓ | ✓ * |
| `resolve_career` | Saves your answer to a question, or skips the claim | ✓ | ✓ * |
| `prepare_resume` | Returns requirements and ranked evidence for a job | ✓ | ✓ |
| `submit_resume` | Checks and saves a draft. It never approves. | ✓ | ✓ |
| `get_resume` | Lists saved resumes, 20 at a time, or opens one | | ✓ |
| `update_resume` | Edits bullets, contact details or evidence in a draft | | ✓ |
| `approve_resume` | Freezes the exact revision you confirmed | | ✓ |
| `set_resume_baseline` | Sets, replaces or clears the default for new drafts | | ✓ |
| `export_resume` | Returns a temporary PDF or Word link | | ✓ |

\* Needs [career access](ai-clients.md#permissions). So does choosing new evidence with `get_resume` and `update_resume`.

### Rules for callers

- **Revisions.** Every career or resume change takes the current revision. If it is stale, read again and ask the user before retrying.
- **Confirmation.** Import, resolve, approve and baseline changes need the user's explicit agreement.
- **Same job text.** Pass `submit_resume` the same description you gave `prepare_resume`. Submitting twice creates two drafts.
- **Bullet positions.** `update_resume` uses the `index` values from `get_resume`. One invalid edit rejects the whole update.
- **Usage.** Results name the client and report zero Pursuit Kit model calls. The model, tokens and cost are unknown.

### Bullet format

```json
{
  "section": "Experience",
  "id": "ev_0123456789ab",
  "source_excerpt": "Built a release dashboard for three services.",
  "text": "Built a release dashboard for three services."
}
```

Use the real ID and an exact quote from `prepare_resume`. Project bullets can also include `project_title`.

## Hosted drafting and approval

1. **Prepare.** The server matches the job and suggests up to four projects, with up to two evidence IDs each.
2. **Submit.** The server recalculates the evidence and checks every citation. A new draft starts at revision 0.
3. **Measure.** Drafts with a summary or baseline get a PDF page count, a suggested page break and a hint when there is room for more evidence.
4. **Edit.** Each successful change adds one to the revision and measures the draft again.
5. **Approve.** The draft needs current evidence, no flagged proposals and at least one visible bullet besides the summary. Approval also adds one to the revision.
6. **Export.** Use the approved revision number. The link stops working after five minutes, or sooner if the client's access is renewed or revoked.

**With or without a summary.** A client can send one or two cited `Summary` bullets. With a summary or baseline, Pursuit Kit keeps the client's outline and only fills in missing profile sections. Without either, it completes the core sections automatically.

**Baseline.** The account stores one approved resume ID and revision. New drafts copy its contact details, match its skills to current notes and prefer its page break. If a skill no longer matches, drafting stops until you fix the note or change the baseline.

## Limits

| Item | Limit |
| --- | --- |
| Job description | 36,000 characters. Hosted drafts need at least 20. |
| Career notes | 90,000 characters |
| Contact fields | 250 characters each |
| Uploaded file | 6 MB as TXT, Markdown, CSV, DOCX or text-based PDF |
| Imported excerpt | 36,000 characters, 100 facts, 500 characters per fact |
| Imported sources | 60 |
| Requirements shown per job | 12: five must-haves, four duties and three preferred |
| Evidence sent to the writer | 48 records |
| Bullets per draft | 24, plus two summary bullets when hosted |
| Bullet length | 280 characters when submitted, 420 when edited |
| Source quote | At least 24 characters, or the whole note if shorter |

## Storage

### Local files

Everything is under `.pursuit-kit/`, which Git ignores. Keep it private.

| Path | Contents |
| --- | --- |
| `career.md` | Career notes |
| `career-versions/` | Earlier versions of your notes |
| `career-review.json` | Imported sources and decisions |
| `contact.json` | Name, contact line and links |
| `references/` | Reference resumes |
| `runs/` | Drafts and approved resumes |
| `settings.json` | OpenCode Go key and model |

### Hosted tables

Tables are in the `pursuit_private` schema. Supabase manages the user accounts themselves.

```mermaid
erDiagram
    pk_accounts ||--o{ pk_runs : owns
    pk_accounts ||--o{ pk_oauth_grants : allows
    pk_oauth_clients ||--o{ pk_oauth_grants : receives
```

| Table | Contents |
| --- | --- |
| `pk_accounts` | Profile, notes, decisions, permissions and optional Stripe IDs |
| `pk_runs` | Each draft or approved resume as one JSON document |
| `pk_oauth_clients` | Registered AI clients |
| `pk_oauth_authorizations` | Pending requests and one-time codes |
| `pk_oauth_grants` | Token digests and expiry times |
| `pk_stripe_events` | Processed payment events |
| `pk_registration` | The one invited account, on private servers using self-signup |

## HTTP routes

Use the browser or MCP for normal work. These routes help when you are changing or debugging the servers.

### Local

GET requests must use a localhost address. POST requests also need the token from `/api/state` in the `X-Pursuit-Token` header.

| Purpose | Routes |
| --- | --- |
| Pages | `/`, `/profile`, `/print/{id}`, `/docx/{id}` |
| State and settings | GET `/api/state`. POST `/api/settings`, `/api/settings/check`. |
| Profile and sources | POST `/api/profile`, `/api/career`, `/api/extract` |
| References | POST `/api/references`, and `/reuse`, `/confirm` or `/remove` under it. GET `/api/references/{id}/bullets`. |
| Matching and drafting | POST `/api/job-match`, `/api/harness/context`, `/api/generate` |
| Review | GET `/api/runs/{id}`. POST `/api/approve`, and `bullet`, `bullet-editor`, `shorten-bullet`, `discard-proposal` or `revise` under `/api/runs/`. |

### Hosted

| Purpose | Routes | Available on |
| --- | --- | --- |
| Health and readiness | `/health`, `/ready` | All |
| Workspace | `/`, `/profile`, `/career`, `/runs/{id}`, `/account/data` | All |
| Export | `/print/{id}`, `/docx/{id}`, `/download/{ticket}` | All |
| Client access | `/connect/client`, `/connect/disconnect`, `/register`, `/authorize`, `/token`, `/.well-known/…` | All |
| MCP | `/mcp` | All |
| Google sign-in | `/auth/google`, `/auth/google/callback` | Public. Others when enabled. |
| Public pages | `/connect`, `/privacy`, `/plugins/{client}.zip` | Public |
| Passwords and codes | `/sign-up`, `/authenticator`, `/activate`, `/reset-password/…` | Private and paid |
| Billing | `/billing/checkout`, `/billing/portal`, `/billing/webhook` | Paid |

`/sign-in` and `/sign-out` exist everywhere. `/account/data` downloads your profile and resumes as JSON. It is a copy of your data, not a full backup.

## Hosted settings

Start from [`hosted.env.example`](../hosted.env.example). [Deployment](deployment.md) explains which ones each setup needs.

| Variable | Purpose |
| --- | --- |
| `PUBLIC_URL` | The site's address, without a trailing slash. Defaults to Render's address. |
| `DATABASE_URL` | PostgreSQL connection. SQLite works only on localhost. |
| `SCHEMA_MODE` | `auto` (default for Render and tests) creates missing tables at startup. `verify` creates nothing and requires provisioning with `python -m hosted.bootstrap`. |
| `GUIDE_ORIGIN` | Optional exact Pages origin allowed to read `GET /ready` from browser JavaScript. No credentials and no wildcard. |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_CONNECT_TIMEOUT` | Connection pool bounds. Defaults match Render. Cloud Run starts with `2`, `1`, `3` and `5`. |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | Supabase project address and public key |
| `HOSTED_COOKIE_KEY` | Encrypts cookies, reset links and downloads. Changing it signs everyone out of the website. |
| `PURSUIT_PUBLIC_SIGNUP` | `true` enables [verified email signup](deployment.md#public-with-email) with MFA and no checkout. Leave owner and Stripe settings empty and Google-only mode off. |
| `INLINE_CONNECT_LOGIN` | `true` renders the sign-in page directly from an unsigned `/connect/client` request, removing one internal 303. Default `false`; enable only after testing the deployment. |
| `PURSUIT_PUBLIC_GOOGLE` | `true` opens signup to verified Google accounts |
| `PUBLIC_SUPPORT_EMAIL` | Contact address on the public `/privacy` page |
| `PURSUIT_OWNER_ID`, `PURSUIT_OWNER_EMAIL` | Turn on private mode. Set both. The ID is a user UUID, or `signup` for self-registration. |
| `GOOGLE_LOGIN_ENABLED` | `true` adds Google sign-in to a private or paid server |
| `RECOVERY_EMAIL_ENABLED` | `true` turns on password reset email |
| `CLAUDE_REDIRECT_URI`, `CHATGPT_REDIRECT_URI`, `GEMINI_REDIRECT_URI`, `OPENCODE_REDIRECT_URI` | Exact return address per client. Gemini is off until set. |
| `CODEX_CALLBACK_PORT`, `CLAUDE_CODE_CALLBACK_PORT` | Default to 19877 and 19878. They must differ from each other and from OpenCode's port. |
| `STRIPE_TEST_SECRET_KEY`, `STRIPE_TEST_PRICE_ID`, `STRIPE_TEST_WEBHOOK_SECRET` | Needed only for the paid pilot. Live keys are refused. |
