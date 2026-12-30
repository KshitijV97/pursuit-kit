# Sign-in flows

How people and AI clients get access to a **hosted** workspace. The local app has no sign-in.

There are two separate kinds of access:

- **Your website session** proves who you are. It lasts one hour.
- **A client grant** lets one AI client use your workspace. It outlives the website session, and you can revoke it.

## Sign-in by deployment

| Deployment | Who can join | Sign-in |
| --- | --- | --- |
| **Open email signup** | Anyone who confirms their email | Password and authenticator code |
| **Public** | Anyone with a verified Google account | Google |
| **Private** | One invited person | Email and password, or Google if enabled, plus an authenticator code |
| **Paid test pilot** | Users the operator created | The same as private |

## Connect an AI client

This is the main path for every deployment. Only the sign-in step differs.

```mermaid
sequenceDiagram
    actor You
    participant C as AI client
    participant P as Pursuit Kit
    C->>P: Register its return address
    C->>P: Ask for access (PKCE)
    P-->>You: Open the browser
    You->>P: Sign in and choose Allow
    P-->>C: One-time code
    C->>P: Exchange code
    P-->>C: Access and refresh tokens
```

| Item | Valid for |
| --- | --- |
| Connection request | 10 minutes |
| One-time code | 2 minutes, single use |
| Access token | 1 hour |
| Refresh token | 30 days, replaced each time it is used |

**Return addresses.** A client can only use an address the server recognizes, and the grant is tied to that exact address. Private and paid servers fix the ports for coding clients. The public server lets them pick a free port when they register.

**Client names.** Names such as "Codex" come from the return address. They help you recognize a connection but don't prove who published the client.

If you choose **Deny**, the client gets an `access_denied` response and no grant.

## Public sign-in with Google

```mermaid
sequenceDiagram
    actor You
    participant P as Pursuit Kit
    participant S as Supabase Auth
    participant G as Google
    You->>P: Continue with Google
    P->>S: Start sign-in
    S->>G: Ask who you are
    G-->>S: Verified identity
    S-->>P: One-time code
    P->>P: Check signature, provider and verified email
    P-->>You: Workspace or consent page
```

The first sign-in creates an empty workspace. If you came from an AI client, the consent page also asks for your resume name and career access choice.

## Private signup

```mermaid
sequenceDiagram
    actor You
    participant P as Pursuit Kit
    participant S as Supabase Auth
    You->>P: Invited email and new password
    P->>S: Create the account
    S-->>You: Confirmation email
    You->>P: Open the link
    You->>P: Set up authenticator
    P-->>You: Workspace or client consent
```

- The website checks the invited address, and [a database trigger](../hosted/private-signup.sql) checks it again. The first matching account takes the only place.
- If you started from a client, open the link in the **same browser** to carry on. Otherwise, confirm anywhere and then sign in.
- For an account the operator already created, `/activate` lets the owner set a first password when recovery email is enabled.

## Password reset

Available on private and paid servers when the operator enables recovery email.

1. Request a reset and open the newest email link. On a private server, any browser works. On the paid pilot, use the browser that made the request.
2. Enter your authenticator code.
3. Choose a new password.

The link lasts at most an hour and works once. Finishing the reset **disconnects every client** and signs you out everywhere. It does not replace a lost authenticator.

## Where each redirect goes

| Step | Path |
| --- | --- |
| Client asks for access | `/authorize` → `/connect/client` → the client's return address |
| Public sign-in with inline login enabled | `/authorize` → `/connect/client` renders the sign-in page directly → the client's return address (one fewer 303) |
| Google sign-in | `/auth/google` → Google through Supabase → `/auth/google/callback` |
| Private signup | `/sign-up` → email → `/sign-up/confirmed` → `/authenticator` |
| Private password reset | `/reset-password` → email → `/reset-password/callback/{ticket}` → `/authenticator` → `/reset-password/finish` |
| Paid pilot password reset | The same, with `/reset-password/callback` and no ticket |

These pages are on the workspace's own address, such as `your-service.onrender.com`. You never need an account at `dashboard.render.com`. That is the operator's console.

Public email workspaces offer the same optional first-profile setup at consent as the Google service. Leaving the fieldset out preserves consent without profile fields; you can finish the profile later. Career editing stays off unless you enable it. On a Mac, the harness shows a cancellable connection status while a cold workspace answers its readiness check, with one total 90-second initial budget.

**Changing the domain** affects every step. Update DNS and TLS, `PUBLIC_URL`, the Supabase Site URL and allowed redirects, Google settings and each client's server address. Then reconnect every client.

## Security details

- Session cookies are encrypted, `HttpOnly`, `SameSite=Lax`, and `Secure` over HTTPS.
- Forms carry a session token, and requests from other sites are refused.
- Private and paid sessions need a token that proves the authenticator step (`aal2`).
- Email and download links act like passwords. Keep full URLs out of logs, chats and issues.

The code is in [`hosted/web.py`](../hosted/web.py), [`hosted/identity.py`](../hosted/identity.py) and [`hosted/connector.py`](../hosted/connector.py).
