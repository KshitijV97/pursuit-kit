# System design and request flows

Read the [user guide](user-guide.md) for the steps you perform and the [interface reference](reference.md) for the code and storage behind each step. These diagrams describe the current implementation unless explicitly labeled otherwise.

## Choose the execution path

```mermaid
flowchart TB
    C["AI client and its active model"]
    C -->|stdio| L["local_mcp.py"]
    L -->|Loopback HTTP| A["app.py on 127.0.0.1"]
    B["Local browser"] --> A
    A --> F["Local .pursuit-kit files"]
    A -->|Optional website generation| G["OpenCode Go"]
    C -->|Streamable HTTP and OAuth| H["Render /mcp"]
    W["Hosted browser"] --> R["Render website"]
    R --> S["Supabase Auth"]
    H --> P["Private Postgres schema"]
    R --> P
    R -. Paid pilot only .-> T["Stripe test mode"]
    A --> D["Shared career, matching and draft rules"]
    H --> D
    R --> D
```

The shared modules run inside each Python process. They do not synchronize storage. The local server binds loopback and the hosted ASGI service uses HTTPS through its host. An MCP client can read only what its chosen adapter exposes. Model inference occurs in the client for MCP drafting.

## Where the browser goes

The operator sets `PUBLIC_URL`, or Render supplies `RENDER_EXTERNAL_URL`. [Render web services](https://render.com/docs/web-services) receive an `onrender.com` hostname. That origin hosts Pursuit Kit's login, consent, review pages and MCP endpoints. The infrastructure console at `dashboard.render.com` is separate. No workspace flow requires a Render dashboard login.

| Starting action | Destination and return | Why |
| --- | --- | --- |
| Public Google signup | Client → consent → Google through Supabase → `/auth/google/callback` → consent → registered client | A verified Google identity creates or opens a workspace. New users can enter a name and enable career imports on the consent screen. |
| Confirm standalone private signup | Supabase verification endpoint → site `/sign-up/confirmed` → `/sign-in` | Confirm the address, then sign in. |
| Private signup from Codex | `/authorize` → `/connect/client` → `/sign-in` → `/sign-up` → email → `/sign-up/confirmed` → `/authenticator` → consent → Codex | The initiating browser holds the signup PKCE verifier and pending request in an encrypted cookie. The email exchange starts an MFA challenge. Only verified users can approve the separate client grant. |
| Recover password in private mode | Supabase verification → site `/reset-password/callback/{ticket}` → `/authenticator` → `/reset-password/finish` | Exchange the provider code, verify the factor and set a new password. |
| Optional Google login in private or paid mode | Site `/auth/google` → Supabase → Google → Supabase → site `/auth/google/callback` | Authenticate the account, then require MFA. Google must be configured separately. |
| Connect a remote client | Site `/authorize` → `/connect/client` → sign-in if needed → consent → client's exact registered callback | Authorize that client to use MCP. |
| Review a draft | Hosted `/runs/{id}` or local `/#history` | Use the browser or review and approve hosted drafts in chat. |

For a custom domain, configure DNS and TLS on the host, set the canonical HTTPS origin without a trailing slash, update Supabase Site URL and allowed redirects, Google settings if enabled, and the MCP URL for each client. Restart, verify discovery and reconnect. Client return URLs remain controlled by the clients. Never redirect to an arbitrary URL supplied by a tool.

## Private registration and login

```mermaid
sequenceDiagram
    actor U as Owner
    participant W as Hosted website
    participant A as Supabase Auth
    participant D as Postgres
    U->>W: Submit invited email and chosen password
    W->>W: Check origin, form token, email and length
    W->>A: Request signup with confirmation redirect
    A->>D: Insert auth user and run registration trigger
    alt Wrong address or occupied registration slot
        D-->>A: Reject insertion
    else First invited account
        D-->>A: Bind UUID in private registration table
        A-->>U: Send confirmation email
        U->>A: Follow verification link
        A-->>W: Return through confirmation route
        W-->>U: Present sign-in
        U->>W: Submit email and password
        W->>A: Authenticate and check confirmed identity
        W->>D: Match the registered UUID
        W-->>U: Enroll or challenge authenticator
        U->>W: Submit six-digit code
        W->>A: Verify factor
        W->>W: Validate upgraded token and owner
        W->>D: Create workspace account if missing
        W-->>U: Onboarding, workspace or pending consent
    end
```

The private signup page checks the invited address before calling Auth. The database trigger also enforces the restriction on direct Auth registrations. Private and paid sessions require a signed token at assurance level `aal2`. Public sessions use a separate cookie stage after verifying a Google OAuth login, the Supabase subject and the provider-confirmed email. The one-hour encrypted session cookie uses HttpOnly, SameSite Lax and Secure in HTTPS deployments. POST forms check a session token and reject a supplied foreign or null origin. The same-origin referrer policy preserves the Origin header on ordinary same-origin submissions.

## Password recovery

```mermaid
sequenceDiagram
    actor U as Owner
    participant B as Requesting browser
    participant W as Website
    participant A as Supabase
    participant M as Browser opening mail
    U->>B: Request a reset
    B->>W: POST reset form
    W->>A: S256 challenge and callback with sealed verifier
    A-->>U: Send one-time link if eligible
    U->>M: Open latest email link
    M->>A: Verify link
    A-->>M: Redirect to site with code
    M->>W: Present ticket and one-time code
    W->>A: Exchange code with original verifier
    alt Invalid, expired or used
        W-->>M: Offer a fresh request
    else Valid owner
        W-->>M: Require authenticator enrollment or challenge
        M->>W: Verify factor and choose new password
        W->>A: Update password
        W->>W: Revoke connector grants
        W->>A: Request global logout
        W-->>M: Return to sign-in
    end
```

Private recovery seals the verifier and configured owner marker for up to one hour. Supabase also enforces its own validity window. Treat the entire URL as sensitive. Keep URLs out of logs, tickets and chat. Paid pilot recovery and Google login retain the verifier in the requesting browser. Signup confirmation is a separate flow. Only the newest email for the intended action should be used.

## Local client startup

```mermaid
sequenceDiagram
    participant C as Coding client
    participant M as local_mcp.py
    participant L as Local HTTP server
    participant F as Private files
    C->>M: Initialize stdio and list tools
    C->>M: Call open_workspace
    M->>L: Connect to loopback
    alt Port closed and start requested
        M->>M: Start app in a background thread
    else Port closed without start
        M-->>C: Request local server startup
    end
    M->>L: GET /api/state
    L-->>M: Local request token
    M->>L: POST /api/career with review action and token
    L->>F: Load local notes and decisions
    L-->>M: Review result
    M-->>C: Loopback link and configured client label
    opt Adapter started the server
        C->>M: Close stdio session
        M->>L: Stop owned instance
    end
```

With no running server and no startup flag, the call ends at the startup error. The bridge does not send the local request token to the model.

## Hosted connector authorization

The two coding clients connect directly to the same HTTPS resource. Each gets a distinct registration and grant. Callback labels are routing information, not verified model identities. Access requires user consent and PKCE.

```mermaid
sequenceDiagram
    participant X as Codex
    participant S as Hosted MCP
    participant D as Owner workspace
    participant C as Claude Code
    X->>S: Authorize with Codex loopback and PKCE
    C->>S: Authorize with Claude Code loopback and PKCE
    X->>S: Import approved note with current revision
    S->>D: Save new revision
    C->>S: Review career
    S->>D: Read same owner and revision
    S-->>C: Updated evidence
    C->>C: Draft using active Claude Code model
    C->>S: Submit cited draft
    S->>D: Save draft with Claude Code attribution
    X->>S: Prepare another resume
    S-->>X: Matched evidence
    X->>X: Draft using active Codex model
    X->>S: Submit cited draft
    S->>D: Save draft with Codex attribution
```

The default Codex callback is `http://127.0.0.1:19877/callback/{id}`. The ID is the URL-safe Base64 encoding of the first nine bytes of SHA-256 of the canonical MCP URL, as used by Codex dynamic registration. Claude Code uses `http://localhost:19878/callback`. Both use exact matching. Private and paid deployments pin these ports. Public Google deployments allow a client-selected unprivileged port at registration and bind the exact URI to the grant. See [client setup](ai-clients.md#codex-and-claude-code).

```mermaid
sequenceDiagram
    participant C as MCP client
    participant S as Pursuit Kit
    actor U as Owner in browser
    participant D as Private database
    C->>S: Discover HTTP resource and authorization metadata
    C->>S: Register one allowed callback
    C->>S: Authorize with state and S256 challenge
    S->>D: Save pending request for 10 minutes
    S-->>U: Open consent and require verified login
    alt Denied
        U->>S: Deny
        S-->>C: Return access_denied and state
    else Approved
        U->>S: Grant access to this client
        S-->>C: Return single-use code and state
        C->>S: Exchange code and PKCE verifier within 120 seconds
        S->>D: Replace code with grant digests
        S-->>C: Access and refresh tokens
        C->>S: Call MCP with access token
        C->>S: Refresh when needed
        S->>D: Rotate grant
        S-->>C: New token pair
    end
```

The server accepts `resume` and optionally `offline_access`. Access lasts one hour and refresh grants last 30 days per issuance. The web session and the MCP token pair are independent. Signing out of the website does not revoke all clients. Disconnect each client from the workspace when access should end.

## Career reconciliation and drafting

```mermaid
sequenceDiagram
    actor U as User
    participant C as Client model
    participant M as MCP tools
    participant E as Career and resume rules
    participant W as Workspace
    C->>M: review_career
    M-->>C: Groups, excerpts, pending questions and revision
    U->>C: Approve importing a source
    C->>M: import_career with current revision
    M->>E: Match claims and detect changes
    opt Different wording describes one fact
        C->>M: compare_career with approved pair
    end
    loop Each unresolved claim
        C-->>U: Show competing evidence
        U->>C: Choose, correct or skip
        C->>M: resolve_career with newest revision
        M->>W: Save decision for these facts
    end
    C->>M: prepare_resume with job description
    M->>E: Rank eligible evidence
    M-->>C: Brief, evidence IDs and locally supplied sections
    C->>C: Write cited bullets using client inference
    C->>M: submit_resume with same job and bullets
    M->>E: Recompute evidence and validate citations
    M->>W: Persist unapproved draft and flags
    M-->>C: Preview, issues, compute label and review URL
    C->>M: get_resume, update_resume
    C-->>U: Show revised content and issues
    U->>C: Confirm this revision
    C->>M: approve_resume
    M->>E: Recheck revision and evidence
    M->>W: Freeze approved snapshot
    C->>M: export_resume for PDF or Word
    M-->>C: Temporary download URL
```

A stale revision requires a fresh read. Unresolved claims stay out of the drafting preview. A changed source can invalidate a decision. Even a saved draft can fail approval after evidence changes. See [local generation](architecture.md) for feedback, safe-list reuse, profile-supplied sections and document layout.
