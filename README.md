# Pursuit Kit

Pursuit Kit helps software and AI platform engineers tailor a resume to a job posting. See which requirements your experience supports, review each drafted bullet beside the note it came from, then export the approved resume as a PDF or editable Word document.

**Try it locally without an account or API key.** You can save career notes, compare sources and match a job before choosing how to draft. If you already use Codex, Claude Code or OpenCode, you can also [start in your AI client](docs/ai-clients.md).

## Clone and start

You'll need Git, Python 3.10 or newer and a browser. On macOS or Linux, run the following commands.

```sh
git clone https://github.com/KshitijV97/pursuit-kit.git
cd pursuit-kit
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

On Windows, create the environment with `py -3 -m venv .venv` and use `.venv\Scripts\python.exe` for the last two commands.

The app opens at [http://127.0.0.1:8765](http://127.0.0.1:8765). If the port is busy, add `--port 8766` to the last command. Press **Ctrl+C** to stop the server.

## Make your first resume

### Career notes example

In a new workspace, open **Career profile**, enter a name and paste these fictional notes. Use one heading per role or project and one fact per bullet. Select **Save profile**.

```markdown
# Work experience
## Software Engineer — Example Co, Sep 2022 – Jul 2025
- Built a Python scheduler for three services.
- Added failure alerts to the deployment dashboard.

# Projects
## Forecast Lab
- Built a daily electricity demand forecast with Python and FastAPI.
- GitHub: https://github.com/example/forecast-lab

# Education
## Bachelor of Engineering — Example University
- Completed coursework in distributed systems.
```

In **New resume**, paste the following job description and select **Match requirements**.

> Build backend services in Python. Experience with Kubernetes is required.

The scheduler supports the Python requirement (**Direct evidence**). Kubernetes appears under **No evidence found**. If you've used it, add a concrete example to your notes and match again.

### From match to export

1. **Check your facts.** Replace the sample with your own notes. If an old resume and a LinkedIn excerpt disagree, use **Add a source** and **Compare sources** to resolve the difference.
2. **Match a real job.** Paste the posting, enter a public HTTPS link or upload a file. Select **Match requirements** and choose which requirements to prioritize or leave out.
3. **Draft.** Save an [OpenCode Go key](https://opencode.ai/docs/console/go/) in **Settings** and select **Generate with feedback**. Or [connect your AI client](docs/ai-clients.md) and ask it to write and submit the draft using its own model.
4. **Review and approve.** Compare each bullet with its cited note. Edit or discard unsupported claims, then select **Approve resume**. The app checks citations and numbers, but you still need to verify the meaning.
5. **Export and reuse.** Print to PDF from your browser or select **Download Word (.docx)**. For your next application, open **History** and choose **Reuse for new job** to start from an approved version.

The [user guide](docs/user-guide.md) covers file imports, feedback and editing approved resumes. Importing text-based PDFs locally requires Poppler's `pdftotext` on your PATH.

## How it works

[app.py](app.py) serves the local HTML, CSS and JavaScript in [static/](static/). [career.py](career.py) reconciles source notes, and [job_match.py](job_match.py) uses rules to rank them against each requirement. Matching runs locally. AI clients can submit drafts through the [Model Context Protocol (MCP)](local_mcp.py) for the same evidence checks.

**Where your data goes.** The local app stores your profile, drafts, references and saved key in the Git-ignored `.pursuit-kit/` folder. Keep it private. Browser generation sends the job description, selected notes and requirement comments to OpenCode Go. Separate contact fields stay local. Connected clients can see the evidence you share with them.

The [hosted workspace](docs/system.md) uses a separate account and PostgreSQL database. It does not sync with local files.

## Development

Run the unit tests from the repository root with `.venv/bin/python -m unittest discover -s tests/unit`. See the [testing guide](docs/testing.md) for browser, hosted and MCP tests with synthetic data.

[Documentation index](docs/README.md) · [Generation diagrams](docs/architecture.md) · [API and storage reference](docs/reference.md) · [Deployment](docs/run-hosted-pilot.md) · [Developer handoff](docs/handoff.md)

The evidence workflow was inspired by [Claude Resume Kit](https://github.com/ARPeeketi/claude-resume-kit).

[Apache 2.0 license](LICENSE)
