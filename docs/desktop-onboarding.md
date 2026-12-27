# Browser-free onboarding in Codex and Claude Code

Use **pursuit-kit-harness** on a Mac with a graphical desktop. A local MCP process opens a private dialog and connects to the same hosted account as the HTTP connector. You can create an account, confirm your address, enroll or verify an authenticator, save a profile and authorize the client without opening the Pursuit Kit website.

## First use

1. Start a fresh Codex or Claude Code session after installation. Ask **“Use pursuit-kit-harness to start onboarding.”** Approve the tool launch if prompted.
2. Check the client and destination printed at the top of the private window. Choose **Create account**. Use **Sign in** for an existing verified account. Enter your invited email and a new password of 12–1,024 characters only in the dialog. Confirm the password. If an error appears under a field, correct it there and continue.
3. In your email app, copy the original link address from the confirmation email without opening it. Paste it into **Verify your inbox**. The dialog clears the clipboard if it still contains that link. A mail client that rewrites links may require you to retrieve the original Supabase link. Never paste the link, password, setup key or verification code into chat.
4. Scan the QR code with your authenticator or enter the setup key manually. Enter the current six-digit code. For a returning account select the existing authenticator.
5. Save your name, contact details and Markdown career notes. Check the permission to let connected apps read notes and excerpts, replace imports and save decisions if you want those capabilities. The choice applies across the workspace. A returning user can keep the existing profile and permissions.
6. Review the requested access and approve only the client you started. Close the success message. Ask **“Call onboarding_status and then open_workspace using pursuit-kit-harness. Show the host and compute source only.”**
7. In the second client, start onboarding and choose **Sign in** with the same account. Use a fresh authenticator code. Keep the existing profile. Each client receives a separate grant.

This flow still requires access to your inbox and authenticator. The private desktop dialog is separate from the conversation. The hosting application still handles document review, approval and downloads. Changing the login path does not enable in-chat export.

## Installation

The [installer](../scripts/install-harness.sh) is tracked under scripts and visible in VS Code. Run it from this repository on macOS. Use Python 3.12 and the optional Qt 6.12 dependencies. Skip environment creation if already set up.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-harness.txt
mkdir -p .pursuit-kit
cp -n scripts/harness.env.example .pursuit-kit/harness.env
```

Edit the private copy. Set PURSUIT_ORIGIN to the HTTPS workspace origin and PURSUIT_AUTH to the matching Supabase project origin. Use plain values without quotes, credentials, paths or trailing slashes. Exporting these variables in the shell takes precedence over the file. Verify both destinations with the operator before signing in.

```sh
bash scripts/install-harness.sh
```

Pass `codex` or `claude` to register one client. Existing entries are preserved. If you move the checkout or change destinations, disconnect and remove the previous entry before reinstalling. The optional HARNESS_PYTHON override must be an absolute path to the prepared interpreter. Restart the client after installation.

Codex saves a user-level entry. Claude Code uses this checkout's local configuration. The harness relies on the default ports configured in [hosted client setup](ai-clients.md#codex-and-claude-code). If the operator changed a port, register the entry manually with the matching `--port NUMBER` argument to harness_mcp.py. No local HTTP listener is needed. Trust the source code of the checkout and the Python environment before entering credentials. The program runs with your local user permissions.

| Server | Storage | How it authenticates |
| --- | --- | --- |
| `pursuit-kit-harness` | Shared hosted workspace | Private desktop dialog, per-client macOS Keychain grant |
| `pursuit-kit-hosted` | Same hosted workspace | Client's native browser OAuth flow, separate grant |
| `pursuit-kit` with local stdio | Local files | Loopback app |

Choose the harness by name when more than one is installed. Its authorization does not populate another client's OAuth configuration. To disconnect, launch onboarding and choose **Disconnect this harness**. This revokes the selected harness grant. To uninstall after disconnecting, run `codex mcp remove pursuit-kit-harness` or `claude mcp remove --scope local pursuit-kit-harness`.

## Resume after interruption

| Situation | Action |
| --- | --- |
| Closed the dialog after signup | Select **Finish email confirmation**. Provide the same credentials and the original link. If already confirmed, choose **Sign in**. |
| Password rejected | Choose a different password and update the confirmation in the same dialog. If you already verified a reset link and authenticator, you can retry while that session is valid. |
| Forgotten password | Choose **Reset password**. Copy the latest reset link, verify your factor and sign in again after changing your password. Password recovery disconnects other grants. **Finish password reset** reuses a pending link. |
| Expired or wrong code | Wait for the next six-digit code. Check your phone clock. A lost enrolled authenticator requires operator recovery. |
| Dialog cancelled | Restart onboarding. Already confirmed email, enrolled factors and saved profile edits persist. No new grant is issued until approval. |
| Status unavailable | Check network and Keychain access, then sign in again if needed. After an interrupted write, review the saved data before retrying. |
| No dialog | Check that the client is running on the Mac's graphical desktop, the checkout still exists, and the Python environment has the desktop dependencies. An SSH-only or cloud sandbox cannot show this Mac dialog. |

## Implementation

```mermaid
sequenceDiagram
    actor U as User
    participant C as Codex or Claude Code
    participant H as Local MCP harness
    participant D as Private desktop dialog
    participant P as Pursuit Kit
    participant A as Supabase
    participant K as macOS Keychain
    C->>H: start_onboarding with no arguments
    H->>D: Launch isolated dialog process
    H-->>C: Pending
    opt New invited account
        U->>D: Enter signup details
        D->>P: Submit signup with CSRF token
        P->>A: Register invited address
        A-->>U: Confirmation email
        U->>D: Paste original link privately
        D->>A: Verify pinned project link
        D->>P: Confirm callback without browser navigation
    end
    D->>P: Sign in and request factor
    P-->>D: Enrollment key or existing factors
    U->>D: Enter authenticator code
    D->>P: Verify and load profile
    U->>D: Review profile and authorize client
    D->>P: Register client and exchange PKCE code
    D->>K: Save renewable grant for client and origin
    C->>H: onboarding_status
    H->>K: Read grant and rotate if needed
    H->>P: Authenticated open_workspace
    H-->>C: Connection status
```

[AccountFlow](../desktop/account.py) uses the existing HTTPS forms and encrypted session cookies with the same CSRF, owner, version and MFA checks. It parses named form controls, validates the Supabase host and action, and reads redirects without following external destinations. Form names and callback shapes are a compatibility dependency. [The dialog](../desktop/wizard.py) renders the QR locally. Passwords, enrollment keys, cookies and one-time codes are never saved by the harness. [The vault](../desktop/vault.py) stores access and refresh grants under the hosted origin and client label and serializes refreshes with a lock file containing no credentials. There is no plaintext fallback.

[The bridge](../desktop/bridge.py) adds two zero-argument tools to the twelve hosted schemas. It forwards business calls to the authenticated remote server and never submits local career files automatically. The client supplies model compute. Onboarding runs outside MCP message streams. A compromised local process, shared clipboard manager or screen recorder remains outside the protection of this design.
