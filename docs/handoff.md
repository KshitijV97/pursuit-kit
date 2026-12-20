# Continue development in Claude Code or OpenCode

Open the repository root in Claude Code with Opus or in OpenCode with your configured DeepSeek V4.1 1214, GLM, Kimi or Qwen model. These are user preferences. Model names, availability, context limits and billing vary by provider. Select a tool-capable model in the client and keep provider credentials out of this checkout. Development works without a live career account.

## Paste this into a fresh session

> Read AGENTS.md and docs/handoff.md. Inspect git status -sb, git log -5 --oneline and the diff against origin/main before editing. Check which task is actually unfinished. Start with the first unchecked acceptance step below and report what you can verify without personal data. Keep the hosted tools deterministic and the client responsible for inference. Run tests with synthetic accounts. Never inspect private notes, local configuration, tokens, clipboard or Keychain contents. Ask me to enter credentials only in the trusted private dialog. Do not deploy or publish without authorization.

## Architecture and boundaries

```mermaid
flowchart LR
  C[Claude Code or Codex] --> H[macOS stdio harness]
  H --> D[Private account dialog]
  D --> K[Keychain grant per client]
  H --> M[Hosted MCP]
  O[OpenCode or web chat] -->|OAuth| M
  M --> T[Shared seven tool schemas]
  T --> E[Career evidence and deterministic matching]
  E --> P[(Private Postgres)]
  T --> V[Draft validation and history]
  V --> P
  W[Review and export UI] --> P
```

- For desktop setup follow [the installer and dialog guide](desktop-onboarding.md). OpenCode uses [remote MCP with browser consent](ai-clients.md). A local stdio workspace is independent of hosted storage. Never silently fall back between them.
- [desktop/bridge.py](../desktop/bridge.py) adds two zero-input onboarding tools, launches a separate process, and forwards the remaining calls. [desktop/account.py](../desktop/account.py) consumes named HTML forms, CSRF values and exact redirects from [hosted/web.py](../hosted/web.py). Test them together when editing markup. The harness never handles passwords through model messages.
- [chat_tools.py](../chat_tools.py) defines the contract. Use review_career, import_career, compare_career and resolve_career with current revisions and explicit user decisions. Changed evidence can reopen a decision. Only enable full source access with consent.
- [hosted/resumes.py](../hosted/resumes.py) ranks evidence and validates cited drafts. The active client writes between prepare_resume and submit_resume. The limit of 48 evidence records in [job_match.py](../job_match.py) is a record cap, not a token limit. The reported zero server model calls is a declaration. Model identity, exact usage and costs remain unknown unless exposed by the consumer. The separate local website can invoke OpenCode Go.
- [static/style.css](../static/style.css) covers screen layouts. Keep print CSS independent. Check desktop and narrow widths, keyboard focus, reduced motion, long labels and a small Mac screen. See [system sequences](system.md) and [interface reference](reference.md).

## Release acceptance

- [x] Track the reusable installer under scripts. Keep destinations in the ignored workspace. Verify repeat installation leaves existing connections intact.
- [x] Exercise the dialog, authorization, recovery and shared profile with synthetic data. The macOS UI test needs the optional desktop dependencies.
- [ ] Verify live owner onboarding in a fresh Codex session. Ask “Use pursuit-kit-harness to start onboarding.” Create the account once or sign in if registered. Copy the newest original email link into the private dialog. Complete TOTP, review profile permissions and approve. Request onboarding_status and open_workspace. Record only client, host, result and compute attribution.
- [ ] Start Claude Code in the checkout. Choose Sign in in the same harness and keep the saved profile. With editing permission, compare review_career revisions across clients without printing the notes. With explicit permission save a harmless test change in one, read it in the other and revert it against the latest revision. Do not replace a real source. Confirm distinct client labels.
- [ ] Check a synthetic job draft with exact evidence IDs, unsupported-number rejection, browser review, approval, Word export and PDF pagination. Record the environment, commit and failures without private content. A connected stdio process alone does not prove account access.

## Verification commands

Use Python 3.12 in an isolated environment. Install the optional desktop dependencies on macOS for the native test.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-hosted.txt -r requirements-test.txt -r requirements-harness.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python -m unittest discover -s tests -t .
.venv/bin/python -m scripts.acceptance sanity
```

See [testing](testing.md) and [deployment](run-hosted-pilot.md). Deploy from `main` after the required checks and merge. Verify the commit shown in Render against the GitHub revision and check the live service before retiring any former deployment branch.

## Next implementation work

1. **P1 — Reduce context and measure it.** Add a test that fails on provider inference in hosted MCP. Measure serialized sizes for fixed fixtures. Add revision-bound job handles, paginated career reads and compact change responses. Reject stale evidence. Preserve the existing schemas until callers migrate. Keep token estimates separate from billing.
2. **P1 — Complete the chat workflow.** Add explicit revision-bound approval, authenticated time-limited exports and editable notes with change previews and undo. Keep approval separate from draft submission. Test revoked access, wrong owner and changed evidence.
3. **P1 — Prepare for multiple users.** Preserve the private owner gate until tenant isolation, registration, deletion, quotas and synthetic reviewer accounts pass independent tests. Never weaken owner MFA for a reviewer.
4. **P2 — Distribute one remote MCP backend.** Prepare separate listings for the [ChatGPT Directory](https://developers.openai.com/plugins/deploy/submission), [Claude connectors](https://support.claude.com/en/articles/13145358-anthropic-software-directory-policy) and [Gemini Connected Apps](https://developers.google.com/connected-apps/gpc/perform-the-steps). Recheck each platform’s requirements, exact callback URLs, publisher verification, reviewer access, privacy policy and tool permissions before submission. Test each with an isolated account. Marketplace users should connect through OAuth without installing the Mac harness. No public listing is assumed.
5. **P3 — Operations.** Benchmark cold starts, storage, error recovery and hosting costs before enabling real billing. LinkedIn remains a manual snapshot until an authorized sync integration is available.
