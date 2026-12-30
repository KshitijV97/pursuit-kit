# Developer handoff

What you need to continue work on Pursuit Kit, by hand or with a coding agent.

## Set up

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-hosted.txt -r requirements-test.txt -r requirements-dev.txt
.venv/bin/pre-commit install
.venv/bin/python -m playwright install chromium
.venv/bin/python -m unittest discover -s tests -t .
```

You need no accounts or keys. On a Mac, add `requirements-harness.txt` to work on the desktop window.

## Start a coding agent

Paste this into a fresh session:

> Read AGENTS.md and docs/handoff.md. Check git status, the last five commits and the diff against origin/main before editing. Look at the release checks and roadmap, and tell me what is unfinished. Use only synthetic data. Never read private notes, local settings, tokens, the clipboard or Keychain. Never ask for credentials in chat. Do not deploy or publish without my approval.

## Where to make a change

| You want to change | Start in | Also check |
| --- | --- | --- |
| How postings are matched | `job_match.py` | `tests/unit/test_job_match.py` |
| Comparing sources | `career.py` | `tests/unit/test_career.py` |
| Claim checks, local drafting | `app.py` | `tests/integration/` |
| MCP tools | `chat_tools.py` | Both servers and the harness use these definitions |
| Hosted drafts and exports | `hosted/resumes.py`, `hosted/layout.py`, `hosted/exports.py` | `tests/hosted/` |
| Hosted sign-in pages | `hosted/web.py` | `desktop/account.py` reads these forms |
| Page styles | `static/style.css` | Narrow screens and keyboard focus |
| Printed resume | `static/resume.css`, `static/print.js` | PDF tests |

See the [architecture](architecture.md) for how these fit together.

## Rules to keep

- **The hosted service never calls an AI model.** The connected client does the writing.
- **Local and hosted data stay separate.** Never fall back from one to the other.
- **Users decide disputed facts and approve revisions.** Tools and models do not.
- **Credentials stay out of chat,** tool results, logs and Git.
- **Tests use synthetic data only.**
- **Docs change with the code.** Update the matching page in the same pull request.

## Before you open a pull request

1. Run the [tests](testing.md) and keep the [pre-commit hooks](testing.md#pre-commit-hooks) installed.
2. Follow the pull request steps in [AGENTS.md](../AGENTS.md) and fill in the [template](../.github/pull_request_template.md).
3. Deploy only from `main`, using the [release steps](deployment.md#day-to-day-operation).

## Release checks still open

Automated tests cover these flows with stand-ins. They still need a person with real accounts.

- [ ] **Codex on a private server.** Complete [desktop onboarding](desktop-onboarding.md), then call `onboarding_status` and `open_workspace`.
- [ ] **Claude Code with the same account.** Check that both clients see the same revision and have different names. With permission, save a harmless note in one, read it in the other, then undo it.
- [ ] **A full synthetic resume.** Draft, reject an unsupported number, approve, and check the Word and PDF files.
- [ ] **Public service with two Google accounts.** Check that neither can see the other's work, following the [deployment checks](testing.md#check-a-real-deployment).

Record the client, site, commit and result without private content.

What to build next is on the [roadmap](roadmap.md).
