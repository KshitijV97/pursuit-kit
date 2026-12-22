# Client-led account access

**Status** · [Hosted Codex OAuth](ai-clients.md#hosted-codex) supports private signup, email confirmation, MFA and consent during the first connection. The [macOS harness](desktop-onboarding.md) provides a browser-free option for Codex and Claude Code. Other clients still need separate live verification.

## Start signup and complete 2FA from the harness

A first-time user should start from the client, confirm their invited identity, enroll or verify a second factor and return to the same task without navigating the workspace dashboard. A returning user should reconnect without reimporting their profile.

```mermaid
sequenceDiagram
    actor U as User
    participant C as Client harness
    participant A as Pursuit Kit authorization service
    participant V as Trusted verification UI
    U->>C: Connect Pursuit Kit
    C->>A: Start a short-lived authorization request
    A-->>C: Pending request and verification instructions
    C-->>U: Show destination and requested permissions
    U->>V: Confirm email and enroll or verify a factor
    V->>A: Complete verification and consent
    alt Approved
        A-->>C: Complete client-bound authorization
        C-->>U: Resume the original task
    else Denied, cancelled or expired
        A-->>C: Stop without a grant
        C-->>U: Explain and offer a fresh attempt
    end
```

### Acceptance checks

- Offer a client-native secure dialog where supported. Otherwise launch a short browser or device authorization step and report completion back to the harness. Evaluate device authorization support per client before selecting a protocol.
- Keep passwords, enrollment secrets, one-time codes, reset links and bearer credentials out of prompts, model-visible tool results, shell history and logs. Use a trusted input surface and client credential store.
- Support first registration, returning MFA, recovery, denial, expiry, retry and revocation. Require the invited identity and preserve the existing account binding. A local adapter must never silently grant hosted access.
- Verify client identity, requested scopes and exact return destination. Reject replay or completion by a different client. Test successful task resumption and cancellation on every supported surface.
- Preserve the existing [hosted coding client callbacks](ai-clients.md#codex-and-claude-code), independent revocation and local adapter when adding client-led MFA.
