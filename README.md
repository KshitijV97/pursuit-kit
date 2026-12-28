# Pursuit Kit

[Claude Code and OpenCode handoff, release checks and roadmap](docs/handoff.md)

Pursuit Kit turns your career notes and a job description into a tailored software engineering or AI platform engineering resume. Review each bullet beside its source, then export the same approved resume as a PDF or editable Word document.

[Documentation index](docs/README.md) · [User guide](docs/user-guide.md) · [System diagrams](docs/system.md) · [Interface reference](docs/reference.md) · [Authentication backlog](docs/roadmap.md)

## Use your own AI chat

**Public Google signup** · On an open deployment, visit `https://YOUR-HOST/connect` for client setup. Connect through Codex, Antigravity, OpenCode, Claude Code or an eligible web chat. Sign in with Google to create a free workspace. [Client instructions, plugin packages and deployment](docs/public-google.md).

**Private deployment**

**Codex** · [Connect with built-in OAuth](docs/ai-clients.md#hosted-codex). Invited users can create an account, confirm their email and verify MFA during the first connection.

**Mac users** · [Sign up, verify MFA and connect from Codex or Claude Code without a browser](docs/desktop-onboarding.md).

[Connect Codex, Claude Code and OpenCode locally or directly to the shared hosted workspace, or configure web chat clients](docs/ai-clients.md). Ask your chat to compare sources and write the resume. Pursuit Kit validates and saves the draft without using the website's AI key. The local OpenCode connection can start the app for you. Web clients require a separate HTTPS deployment and an eligible account.

## Clone and start

You need Git, **Python 3.10 or newer**, and a browser. The app runs on your computer. For generation from the website, connect OpenCode Go. To draft with an AI client you already use, see [Draft from an AI client](docs/ai-clients.md).

```sh
git clone https://github.com/KshitijV97/pursuit-kit.git
cd pursuit-kit
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

On Windows, create the environment with `py -3 -m venv .venv`, then use `.venv\Scripts\python.exe` for the last two commands. The app opens at [http://127.0.0.1:8765](http://127.0.0.1:8765). If the browser doesn't open, visit that address manually. If the port is taken, append `--port 8766` to the app command. Press **Ctrl+C** in the terminal to stop the app.

For the separate hosted implementation, see the [paid pilot setup](docs/run-hosted-pilot.md).

## Bring your career sources together

In **Career profile**, save your contact details and original notes. Use **Edit career facts** to search by keyword, change a heading or correct one fact without rewriting Markdown. Open **Saved decisions** to undo a correction.

1. Select **Add a source**. Choose Resume, LinkedIn or Note. Give it a recognizable label and select the matching role or project. Choose **New role or project** if needed.
2. Paste one role's excerpts, one fact per line. The local app also extracts documents and can load a saved reference. Trim the text to the selected role before comparing. Put a conflicting role title or date range in **Role and dates from this source**. LinkedIn uses a manual snapshot.
3. Select **Compare sources**. Matching sentences with different numbers are grouped. For a differently worded claim, paste it alone and choose the original note to compare. The comparison uses rules and makes no AI requests. Check for differences it missed.
4. Choose a version, write a correction or skip the claim. New claims need confirmation. An unresolved heading holds back that entire role. Open **Preview notes used for drafting** to see the combined evidence.
5. To refresh a source, import the same source type and label for that role with its complete updated excerpts. A changed set of values reopens the affected question. Review changes before approving an older draft.

Your local review data lives in the private `.pursuit-kit/career-review.json` file. Hosted reviews live in your account. The two workspaces are separate. [Connected app permissions and tools](docs/ai-clients.md#career-review-tools)

## Make your first resume

1. **Connect your model.** In [OpenCode Console](https://opencode.ai/auth), create a personal API key under **Account → Personal API keys** in the workspace that has Go. If you choose restricted permissions, enable **Models → Request**. In Pursuit Kit, open **Settings** in the top bar, paste the key, and click **Save settings**. **Test Go key** checks access to the usage endpoint. Generating a draft also requires permission to request the selected model. [OpenCode key instructions](https://opencode.ai/docs/console/api/#personal-api-keys)
2. **Save your career profile.** Open **Career profile** in the navbar. Add your name, contact line, links, work experience, projects, and education. Use a heading for each role or project and one fact per bullet. Use the career library above to confirm additional evidence.
3. **Start a draft.** On the main page, paste a job description, enter a public HTTPS posting, or upload a file. TXT, Markdown, CSV, DOCX, and text-based PDFs work. PDF imports need Poppler's `pdftotext` on your PATH (`brew install poppler` on macOS). If a posting requires sign-in or a PDF is scanned, paste the text.
4. **Match the role and review the draft.** Click **Match requirements** to see direct evidence, related experience and gaps before using OpenCode Go. Open any requirement to add a comment, prioritize it, or leave it out. Click **Generate with feedback** or **Generate draft** when ready. An existing draft offers **Apply feedback and regenerate**, which saves a new version in History. Compare each bullet with its source and click **Approve resume** when it reads accurately. Open **Print / Save PDF** and choose **Save as PDF** in the browser. The preview fits up to two US Letter pages.
5. **Find it again.** **Resume history** on the main page holds your drafts. Approved resumes have **Print / Save PDF** and **Download Word (.docx)** links.

## Reuse wording for the next job

- **Use an approved resume.** Click **Reuse for new job** beside an approved resume in History. You can also choose **Recommend an approved resume for this job** in the new resume form. Enter the new job description and generate a draft.
- **Use your own safe list.** Under **Reference resumes**, paste or upload a resume and select **Add this resume to my safe list**. Repeat for other resumes, or mark existing references with **Add to safe list**. Tick **Use my safe list** when drafting. You can use it alongside a History resume.
- **Confirm the evidence.** Beside a safe-list resume, choose **Confirm evidence**. The app joins wrapped PDF lines into bullets. Pick a bullet, edit its wording if needed, and choose the career note that supports what you did and the result. A confirmation applies to that wording and note. If the note changes, confirm it again.
- **Check what carried over.** Review shows the origin and current note for each reused bullet. The app can reuse an exact, unique evidence match without confirmation. When a new proposal fails a check, verified bullets remain saved. Discard the flagged proposals or correct the facts and generate again before approving.

## Edit and approve a resume

1. Open a draft from **History** or generate a new one. Use **Edit** next to a bullet to change its wording or choose the note that supports it. Expand **Related job requirements** to see what that bullet helps address.
2. Shorten the sentence yourself or choose **Suggest shorter wording**. This optional request sends only the bullet and its selected note to OpenCode Go. Review the suggestion before clicking **Save bullet**.
3. Use **Restore original** to undo a wording edit. **Remove** takes a bullet out of the draft, and **Restore** adds it back in its original position. Use **Fix proposal** to correct and recheck a flagged bullet individually.
4. Click **Approve resume**, then **Open printable resume** to save the reviewed version as a PDF. To edit an approved resume, choose **Create editable copy**. Both versions stay in History.

### What counts as marketable wording

Pursuit Kit leads with relevant work and uses language an engineering hiring manager can understand. A strong bullet names what you did, what system or problem you worked on, and a result when the notes support it. The job description informs which facts to highlight. Keep genuine technical keywords, and use ownership verbs and numbers only when the career note supports them. For example, “Tuned SQL queries and added covering indexes to reduce I/O” tells the reader more than “Responsible for cutting-edge database optimization.”

Degrees, dates, coursework, and skills come directly from the applicable profile notes. Google Cloud work can demonstrate cloud skills that transfer to an Azure role. The draft describes the platform and work you actually used.

The generator aims for two pages when it has enough relevant evidence and keeps sparse resumes to one page. It favors up to four reasonably sized bullets per role, project, or hackathon. In the PDF, a project's title links to its website when available, and repository URLs appear as visible text beside the project.

## Career notes example

```markdown
# Work experience
## Software Engineer — Example Co, Sep 2022 – Jul 2025
- Built a release dashboard that tracks failed deployments across three services.

# Projects
## Forecast Lab
- Built a daily electricity-demand forecasting app with Python and FastAPI.
- Resume title: Electricity Demand Forecasting App
- GitHub: https://github.com/example/forecast-lab
- Website: https://example.com/forecast-lab

# Education
## Bachelor of Engineering — Example University
- Completed coursework in distributed systems.
```

Use real dates in work headings so Experience sorts newest first. Under each project, `Resume title:` controls the plain-English heading. GitHub and website links are embedded automatically wherever they are saved for an included project.

## How it works

See the [resume generation diagrams](docs/architecture.md) for how the app combines your notes with a job description, checks the draft, and produces a printable resume.

Your notes, saved drafts, reference resumes, and key live in the Git-ignored `.pursuit-kit/` folder. Back up that folder privately if you want to move to another computer. Drafting sends the job description and eligible career notes to OpenCode Go. The app keeps the separate contact fields local and sends only style statistics from an optional reference resume. The review step matters because citation and number checks cannot prove that every paraphrase is accurate.

The evidence workflow was inspired by [Claude Resume Kit](https://github.com/ARPeeketi/claude-resume-kit). See the [MVP verification guide](docs/testing.md) for acceptance criteria, local tests, and GitHub status reporting.

[Apache 2.0 license](LICENSE)
