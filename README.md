# Pursuit Kit

**Tailor your resume to a job posting using your own experience.**

Find relevant experience, spot gaps and trace each drafted bullet back to your notes.

## Start in your AI assistant

[Connect to the public workspace](https://pursuit-kit-public.onrender.com/connect) with Google to use Pursuit Kit from Codex, Claude Code, OpenCode, Antigravity or a supported web chat. No local installation is needed. See [Connect an AI client](docs/ai-clients.md) for the steps.

**Using an email and password?** If your workspace supports [open email signup](docs/deployment.md#public-with-email), you can register with any email you can verify. On a Mac, [install the desktop harness](docs/desktop-onboarding.md#install), start a fresh Codex or Claude Code session and ask

> Use pursuit-kit-harness to start onboarding.

Confirm your email, set up your authenticator and save your career profile in the private window. Keep passwords and confirmation links out of chat. You can also [connect with browser authorization](docs/ai-clients.md#private-workspace).

Once connected, attach a job posting and ask

> Compare this job with my career notes. Show me any gaps and save a cited resume draft for review.

[User guide](docs/user-guide.md) · [Try it locally](#clone-and-start)

## From job posting to resume

| Step | What you do |
| --- | --- |
| **Build your profile** | Save your notes and compare them with past resumes or LinkedIn excerpts. |
| **Match a job** | Paste a posting, add a public link or upload a file to see how your experience matches. |
| **Draft** | Choose what to emphasize, then draft with a connected AI client or [OpenCode Go](https://opencode.ai/docs/console/go/) in the browser. |
| **Review** | Compare each bullet with its source. Edit or remove unsupported claims before approval. |
| **Export** | Save a PDF or editable Word document. Reuse approved wording from **History**. |

## Clone and start

**No account or API key is needed for local matching.** You’ll need Git, Python 3.10+ and a browser.

```sh
git clone https://github.com/KshitijV97/pursuit-kit.git
cd pursuit-kit
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open [Pursuit Kit](http://127.0.0.1:8765) if the browser doesn’t launch. Press **Ctrl+C** to stop the server.

<details>
<summary>Windows, port conflicts and PDF imports</summary>

- On Windows, run `py -3 -m venv .venv` and use `.venv\Scripts\python.exe` for the last two commands.
- If port 8765 is busy, add `--port 8766` to the last command.
- To import text-based PDFs, install Poppler and make sure `pdftotext` is on your PATH.

</details>

## Career notes example

In a new **Career profile**, enter a name, paste these fictional notes and select **Save profile**.

```markdown
# Work experience
## Store Supervisor — Example Market, 2022–2025
- Prepared weekly staff schedules for 18 employees.

# Projects
## New hire training
- Created a checklist for opening and closing the store.

# Education
## Example College
- Completed a certificate in retail management.
```

In **New resume**, paste this posting and select **Match requirements**.

> Experience preparing weekly staff schedules is required. Experience managing vendor contracts is preferred.

| Requirement | What you’ll see |
| --- | --- |
| Staff scheduling | **Related evidence** links to the note about 18 employees. |
| Vendor contracts | **No evidence found**. Add a specific example only if you’ve done this work. |

**Applying outside engineering?** Choose **Use job description** under **Role focus**. Check for missed skills and technical jargon because matching and browser drafting currently favor engineering roles.

## How it works

- **Matching** runs locally without an AI request.
- **Browser drafting** uses an OpenCode Go key saved in **Settings**. The posting, selected notes and comments go to the provider. Separate contact fields stay local.
- **Connected clients** use their own model to draft from the evidence you share.

<details>
<summary>Architecture, storage and developer tools</summary>

```mermaid
flowchart TD
    A[Career notes] --> C[Local matching]
    B[Job posting] --> C
    C --> D[AI client or OpenCode Go]
    D --> E[Evidence checks]
    E --> F[Your review and approval]
    F --> G[PDF or Word]
```

- **Local app** — [Python server](app.py), [browser interface](static/) and [rule-based matching](job_match.py).
- **Storage** — Keep `.pursuit-kit/` private. It contains your profile, drafts, references and saved key. The [hosted workspace](docs/architecture.md) uses a separate PostgreSQL database with no automatic sync.
- **AI clients** — The [MCP adapter](local_mcp.py) lets connected clients retrieve evidence and submit drafts for validation.

Run unit tests with `.venv/bin/python -m unittest discover -s tests/unit`.

[Testing](docs/testing.md) · [Architecture](docs/architecture.md) · [API reference](docs/reference.md) · [Deployment](docs/deployment.md) · [All documentation](docs/README.md)

</details>

---

The evidence workflow was inspired by [Claude Resume Kit](https://github.com/ARPeeketi/claude-resume-kit) · [Apache 2.0 license](LICENSE)
