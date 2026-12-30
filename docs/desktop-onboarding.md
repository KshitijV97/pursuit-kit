# Desktop onboarding on a Mac

Sign up for a Pursuit Kit workspace with email signup from Codex or Claude Code without using its website. A private window on your Mac handles your password, authenticator and profile, so none of it passes through the chat.

> [!NOTE]
> This works with open email registration and private invitations. For the public Google service, [connect your client directly](ai-clients.md#public-service).

You need macOS with a graphical desktop, Python 3.12, your email, an authenticator app, and the workspace and Supabase addresses from your operator or **Mac setup details** on the workspace homepage. Private servers require the invited address.

## Install

Run these from the repository folder.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-harness.txt
mkdir -p .pursuit-kit
cp -n scripts/harness.env.example .pursuit-kit/harness.env
```

Edit `.pursuit-kit/harness.env`. Use plain `https://` addresses with no quotes or trailing slashes.

| Setting | Value |
| --- | --- |
| `PURSUIT_ORIGIN` | Your workspace address |
| `PURSUIT_AUTH` | The matching Supabase project address |

Then install for both clients, or add `codex` or `claude` to choose one:

```sh
bash scripts/install-harness.sh
```

Restart the client. The installer leaves an existing `pursuit-kit-harness` entry unchanged. If you move the checkout or change addresses, disconnect and remove the old entry first.

## Create your account

1. In a new session, ask **"Use pursuit-kit-harness to start onboarding."**
2. Check the client and address at the top of the window. Choose **Create account**, or **Sign in** if you already have one.
3. Enter your email and a password of at least 12 characters.
4. In your email, **copy** the confirmation link without opening it. Paste it into the window.
5. Scan the QR code with your authenticator app and enter the six-digit code.
6. Fill in your profile. Decide whether connected apps may read and edit your [career notes](ai-clients.md#permissions).
7. Approve the client, then ask **"Call onboarding_status and then open_workspace using pursuit-kit-harness."**

For a second client, start onboarding there and choose **Sign in** with the same account. Each client gets its own access.

If the workspace is asleep, the harness shows a cancellable **Connecting to your workspace** window while it checks readiness in the background. It uses one 90-second total budget across safe readiness checks; choosing **Cancel** stops waiting without sending your credentials.

## If you get stuck

| Problem | What to do |
| --- | --- |
| You closed the window after signing up | Reopen it and choose **Finish email confirmation**. If you already confirmed, choose **Sign in**. |
| You forgot your password | Choose **Reset password** and paste the newest link. This disconnects your other clients. |
| A code is rejected | Wait for the next code and check your phone's clock. |
| You lost your authenticator | Contact the operator. |
| No window appears | Check that the client runs on the Mac's desktop, not over SSH or in the cloud, and that the checkout hasn't moved. |
| Status is unavailable | Check your network and Keychain access, then sign in again. Check your saved data before repeating an edit. |

## Disconnect or uninstall

Start onboarding and choose **Disconnect this harness**. Then remove the entry for your client:

```sh
codex mcp remove pursuit-kit-harness
```

```sh
claude mcp remove --scope local pursuit-kit-harness
```

## How it works

```mermaid
sequenceDiagram
    actor You
    participant C as AI client
    participant H as Harness
    participant W as Private window
    participant P as Hosted workspace
    C->>H: start_onboarding
    H->>W: Open separate process
    You->>W: Password, email link, code
    W->>P: Sign in and approve this client
    W->>W: Save access in macOS Keychain
    C->>H: Use a Pursuit Kit tool
    H->>P: Forward the call with saved access
    P-->>C: Result
```

| Part | Role |
| --- | --- |
| [`desktop/bridge.py`](../desktop/bridge.py) | Adds `start_onboarding` and `onboarding_status`, and forwards the twelve hosted tools |
| [`desktop/wizard.py`](../desktop/wizard.py) | Draws the private window and the QR code |
| [`desktop/account.py`](../desktop/account.py) | Submits the website's own forms and checks every address it follows |
| [`desktop/vault.py`](../desktop/vault.py) | Keeps one renewable grant per client and address in Keychain |

- Passwords, setup keys, codes and cookies are never saved. There is no plain-text fallback.
- The harness never uploads local career files by itself.
- `account.py` depends on the form names in [`hosted/web.py`](../hosted/web.py). Test them together when either changes.
- The default ports are 19877 for Codex and 19878 for Claude Code. If the operator changed them, register the client by hand with `--port`.
- It can't protect you from malicious software, a shared clipboard tool or a screen recorder on your Mac.
