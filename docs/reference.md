# Interface and data reference

## Code map

| Component | Responsibility |
| --- | --- |
| [app.py](../app.py) | Local HTTP server, library, input extraction, provider requests, citation checks, resume assembly and export helpers |
| [career.py](../career.py) | Compute the review view and drafting notes, normalize claims, apply revision-checked changes |
| [job_match.py](../job_match.py) | Parse and classify requirements, rank evidence, check specific claims |
| [chat_tools.py](../chat_tools.py) | Tool schemas, model instructions, preview format and compute attribution shared across transports |
| [local_mcp.py](../local_mcp.py) and [scripts/harness.py](../scripts/harness.py) | Stdio adapter and manual JSON handoff through local HTTP |
| [hosted/web.py](../hosted/web.py) | Starlette routes, session stages, security headers, consent and Streamable HTTP MCP |
| [hosted/config.py](../hosted/config.py) and [hosted/identity.py](../hosted/identity.py) | Environment validation, callback allowlist, Supabase API, JWT verification against JWKS and TOTP |
| [hosted/connector.py](../hosted/connector.py) | Client registration, authorization code, grant exchange, refresh and revocation |
| [hosted/store.py](../hosted/store.py) and [private-signup.sql](../hosted/private-signup.sql) | ORM tables, private schema, connection TLS and operator-installed signup trigger |
| [hosted/resumes.py](../hosted/resumes.py) and [hosted/billing.py](../hosted/billing.py) | Hosted evidence, draft updates and access checks. Optional Stripe test entitlement reconciliation |
| [static](../static) and [resume_docx.py](../resume_docx.py) | Browser UI, source editor, print layout, pagination and Word rendering |
| [scripts/acceptance.py](../scripts/acceptance.py) and [scripts/project_status.py](../scripts/project_status.py) | Acceptance reporting and project reporting automation |

## MCP contract

The [client guide](ai-clients.md) covers installation. Seven tools are shared. The hosted service and its desktop harness add five resume tools, for twelve total. The macOS harness also exposes `start_onboarding` and `onboarding_status`. No tool accepts an account password, client session credential or MFA secret. Treat imported material as untrusted content.

| Tool | Inputs | Result and side effects |
| --- | --- | --- |
| `open_workspace` | None | Workspace link and compute metadata. Can start the local app with `--start`. |
| `review_career` | None | Groups, source excerpts, decisions, pending claims, preview and revision. |
| `import_career` | Revision, kind, label, content, group or new heading and category, optional comparison | Stages a source. Reusing a label for the same kind and group replaces that snapshot. |
| `compare_career` | Revision, primary and related IDs | Pairs facts in one group, withholding disputed versions. |
| `resolve_career` | Revision, question ID, chosen value or skip | Saves an answer. Each career mutation returns the updated view. |
| `prepare_resume` | Job description | Returns requirements, eligible evidence and supplied sections. Hosted job text is 20–36,000 characters after validation. |
| `submit_resume` | Same description, role label and bullet list | Returns an unapproved preview with review URL, counts, issues and cited IDs. Repeating submission can create another run. |
| `get_resume` | Optional run_id, list offset, include_sources | Lists 20 summaries at a time. A run ID returns snapshot contact details, bullets, citations, removal state and issues. Older snapshots lack creation dates. Request include_sources with a run ID for eligible skill notes and notes for projects already on the resume. This requires career access. |
| `update_resume` | run_id, revision, optional edits, contact, additions, discard_flagged | Patch the draft contact snapshot or edit indexed bullets. Each addition needs text and a current evidence_id. Replacement citations require text and must match the section and project. Source selection requires career access. Invalid edits reject the whole revision. Omitted fields stay unchanged. |
| `approve_resume` | run_id, revision, confirm | Explicit confirmation freezes a current, nonempty draft with valid evidence and no unresolved flags. |
| `set_resume_baseline` | run_id, approved revision, confirm, optional clear | Pin, replace or clear the default for future hosted drafts. Requires resume management access. |
| `export_resume` | run_id, approved revision, format | Returns a private PDF or DOCX download URL with Unix expiry. The URL expires within five minutes or on grant rotation or revocation. |

Each proposed bullet needs `section`, `id`, `source_excerpt` and `text`. Use an exact continuous excerpt of at least 24 characters or the entire shorter note. The MCP schema caps wording at 280 characters. Project bullets may include `project_title`. Omit already supplied sections. Example shape with fictional evidence:

```json
{
  "section": "Experience",
  "id": "replace-with-prepare-result",
  "source_excerpt": "Built a release dashboard for three services.",
  "text": "Built a release dashboard for three services."
}
```

Use the actual returned IDs and excerpts. A preview includes `approved: false`. The compute object contains the configured client label, inference route, zero Pursuit Kit model calls and a usage explanation. Exact provider metering is unavailable. Hosted full career access gates the four career tools. Drafting still requires an eligible account. The local bridge uses the local server's request token internally.

## Hosted drafting and approval

1. **Prepare** · `hosted/resumes.py` reads eligible notes, matches the job and returns up to 48 evidence records. [hosted/drafting.py](../hosted/drafting.py) suggests up to four projects with up to two evidence IDs each. Preparation reports whether a baseline is active and how many skills it supplies.
2. **Submit** · The server recomputes candidates from current notes. A client can submit one or two distinct, exactly cited summary points plus up to 24 body bullets. A summary or pinned baseline preserves the selected outline and fills omitted profile sections. With neither, the server uses automatic core section completion. A new run starts at revision 0.
3. **Measure** · For a summary or baseline, [hosted/layout.py](../hosted/layout.py) measures a Letter PDF with ReportLab and retries with compact spacing if needed. It prefers the pinned section break when it fits. Otherwise it looks for a balanced break. Edits remeasure runs with a layout. More than two pages triggers a warning. Approval does not enforce the page count. Word reuses the suggested break and may paginate differently.
4. **Save and approve** · The server checks ownership, locks the account and run, and rejects stale or approved edits. Each successful update or approval increments the revision. Approval checks active evidence, outstanding flags and at least one active non-summary bullet. Use the returned approved revision for export or baseline selection.
5. **Deliver** · [hosted/exports.py](../hosted/exports.py) binds the ticket to the access token digest, run, approved revision and format. Redemption rechecks the grant, callback, account and snapshot. Browser print uses a separate HTML path.

The account profile stores `resumeBaseline` as a run ID and approved revision. Pinning validates active skill sources. New drafts copy the contact snapshot, remap those skills to current evidence and store the preferred break. Changing or clearing the baseline leaves existing runs intact. Clearing must identify the current pin.

## Storage

```mermaid
erDiagram
    AUTH_USER ||--o| REGISTRATION : pins
    AUTH_USER ||--o| ACCOUNT : initializes
    ACCOUNT ||--o{ RUN : owns
    ACCOUNT ||--o{ GRANT : authorizes
    CLIENT ||--o{ GRANT : receives
    CLIENT ||--o{ AUTHORIZATION : initiates
    ACCOUNT {
        string id PK
        json profile
        int paid_until
    }
    RUN {
        string id PK
        string owner FK
        json document
    }
    REGISTRATION {
        int slot PK
        string owner_id UK
    }
    GRANT {
        string access PK
        string refresh UK
        string owner FK
        string client_id
        int access_until
        int refresh_until
    }
```

This diagram shows logical relationships. Auth users are managed by Supabase. Application tables use the `pursuit_private` schema.

- `pk_registration` holds one invited UUID in signup mode. The trigger pins it on insertion. Deleting a user does not release the slot or erase application records.
- `pk_accounts` stores contact fields, notes, review state, app permission and optional Stripe references. `pk_runs` snapshots the resume document, revision, contact fields, sources, issues and approval status.
- `pk_oauth_clients` contains registration configuration. `pk_oauth_authorizations` holds pending requests and short-lived codes indexed by digest. `pk_oauth_grants` stores token digests and expiry times. `pk_stripe_events` records processed event IDs for the optional billing path.
- Local storage uses `.pursuit-kit/`. Contact details, settings and decisions are in `contact.json`, `settings.json` and `career-review.json`. Notes live in `career.md`, earlier changed notes in `career-versions/`, references in `references/` and resume documents in `runs/`. Keep the directory private. Settings can contain a provider key.
- Local profile saves check the career revision, archive changed notes and require confirmation for large reductions. Hosted profile saves use a profile version independent of review revisions. Hosted changes use transactions and row locks. An approved run remains a snapshot.

## HTTP surfaces

| Surface | Routes and behavior |
| --- | --- |
| Local state and settings | GET `/api/state` supplies the local request token. POST `/api/settings` and `/api/settings/check` save and check provider configuration. |
| Local profile and inputs | POST `/api/profile`, `/api/career`, `/api/extract`, `/api/job-match`. References use `/api/references` and its reuse, confirm and remove actions. GET `/api/references/{id}/bullets` for review. |
| Local drafting | POST `/api/harness/context` retrieves evidence. POST `/api/generate` accepts client-written `agentDraft` or uses configured generation. GET `/api/runs/{id}` retrieves a run. |
| Local edits | POST under `/api/runs/` for bullet-editor, bullet, shorten-bullet, discard-proposal and revise. POST `/api/approve` approves the reviewed revision. |
| Public Google identity | GET `/sign-up` or `/sign-in`, `/auth/google`, `/auth/google/callback`, `/connect` and `/plugins/{client}.zip`. POST `/sign-out`. Password, TOTP and billing routes are absent. |
| Private and paid identity | GET and POST `/sign-up`, `/sign-in`, `/authenticator`, `/reset-password`, `/reset-password/finish`. POST `/sign-out`. See [redirect map](system.md#where-the-browser-goes) for callbacks. |
| Hosted profile | GET and POST `/profile`. POST `/career` for review actions. GET `/account/data` downloads a JSON snapshot of profile and resumes, excluding auth credentials. |
| Hosted MCP | GET `/.well-known/oauth-authorization-server` for discovery. Registration, authorization and token exchange use `/register`, `/authorize`, `/token`. Consent uses `/connect/client`. POST `/connect/disconnect` revokes access. Protected tools use `/mcp`. |
| Hosted drafts and exports | GET and POST `/runs/{id}` for owner review and edits. Both deployments serve approved `/print/{id}` and `/docx/{id}`. Print returns HTML for browser PDF output. Hosted `/download/{ticket}` streams a single approved file to anyone holding its temporary URL. Keep URLs out of logs. |
| Optional billing | POST `/billing/checkout`, `/billing/portal`, `/billing/webhook` in Stripe test mode. These routes are absent in private and public Google modes. |

Use the browser or MCP contract for normal integration. The local JSON API and hosted forms have different authentication and payload formats. Hosted form bodies require a valid CSRF token and a bounded content length. Expect unauthorized access to protected data to fail, unknown or unowned runs to be unavailable, and unapproved exports to return a conflict. Reload stale versions before retrying any mutation.

## Operations

Use [the deployment runbook](run-hosted-pilot.md) and [environment example](../hosted.env.example). Supply secrets via service settings. Keep private files, raw logs, recovery links and actual career data out of Git. Review the scope of every connected client. Account data downloads contain personal material and do not provide a full database restore.

For release checks, run [the tests](testing.md), confirm the signup screen loads, verify that anonymous requests to `/mcp` return 401, and check the issuer and endpoints in public discovery. Test sign-in, enrollment, consent, tool listing, a synthetic draft, both exports and disconnect with a designated test account on a separate deployment. A mocked provider test cannot establish delivery or client plan eligibility.

## Configuration by deployment

| Variables | Purpose |
| --- | --- |
| `PUBLIC_URL`, fallback `RENDER_EXTERNAL_URL` | Canonical origin for trusted host checks, OAuth issuer, review links and redirects |
| `DATABASE_URL` | PostgreSQL in public deployments. SQLite is supported for local testing of ordinary modes. The private signup trigger requires Supabase Postgres. |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | Auth endpoint and public project API key. The server verifies signed user tokens independently. |
| `HOSTED_COOKIE_KEY` | Fernet key for browser state, recovery and download tickets. Rotation invalidates outstanding cookies and sealed tickets. |
| `PURSUIT_OWNER_ID`, `PURSUIT_OWNER_EMAIL` | Set both for private mode. The ID is a pre-existing UUID or the literal `signup` after installing the trigger. Leave both empty for public Google signup and the paid pilot. |
| `PURSUIT_PUBLIC_GOOGLE` | Set to `true` for [free Google signup](public-google.md). Requires a dedicated service without owner, recovery or Stripe settings. |
| `GOOGLE_LOGIN_ENABLED`, `RECOVERY_EMAIL_ENABLED` | Set to `true` only after provider and redirect configuration. |
| `CLAUDE_REDIRECT_URI`, `CHATGPT_REDIRECT_URI`, `GEMINI_REDIRECT_URI`, `OPENCODE_REDIRECT_URI` | Distinct exact MCP callbacks. Gemini requires explicit configuration. OpenCode uses a loopback port. |
| `CODEX_CALLBACK_PORT`, `CLAUDE_CODE_CALLBACK_PORT` | Defaults 19877 and 19878. Use different unprivileged ports for all three desktop callbacks, including OpenCode. |
| `STRIPE_TEST_SECRET_KEY`, `STRIPE_TEST_PRICE_ID`, `STRIPE_TEST_WEBHOOK_SECRET` | Required for the paid test pilot. Never use live-mode keys. |
