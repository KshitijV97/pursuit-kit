# User guide

This guide takes you from career notes to an approved resume.

```mermaid
flowchart LR
    A[Save career notes] --> B[Match a job]
    B --> C[Draft]
    C --> D[Review each bullet]
    D --> E[Approve]
    E --> F[PDF or Word]
    D -->|Needs work| C
```

## 1. Open your workspace

| Workspace | How to open it |
| --- | --- |
| **Open email signup** | [Start in Codex or Claude Code on a Mac](desktop-onboarding.md) or [authorize your client in a browser](ai-clients.md#private-workspace). Verify your email and set up an authenticator. |
| **Local** | Run `.venv/bin/python app.py` and open [127.0.0.1:8765](http://127.0.0.1:8765). First time? Follow [Clone and start](../README.md#clone-and-start). |
| **Public, with Google** | [Connect an AI client](ai-clients.md) or open the service's website and choose **Continue with Google**. |
| **Private, by invitation** | Open `/sign-up` on your operator's site, or use [desktop onboarding](desktop-onboarding.md) on a Mac. You'll need your invited email and an authenticator app. |

## 2. Save your career notes

Open **Career profile**, enter your name and contact details, and add your notes. Use:

- `#` for a section, such as work experience, projects, education or skills
- `##` for one role or project
- `-` for one fact per line

```markdown
# Work experience
## Software Engineer at Example, 2022–2025
- Built a scheduler for 3 services using Python.
- Added failure alerts to the deployment dashboard.

# Skills
- Python and SQL
```

Tips for good notes:

- **Be specific.** With the notes above, "Built a Python scheduler for 3 services" is supported. A claim about reducing downtime is not.
- **Say what you did.** If your team migrated five services and you owned three, write that down.
- **Mark anything unsure.** Notes containing `[confirm]`, `[verify]`, `[unverified]` or `[do not claim]` stay out of drafts.
- **Keep training separate.** Use a **Courses** section for training and **Certifications** for credentials.

Markdown files in the repository folder are not imported automatically. Paste the content into **Career profile**.

## 3. Compare other sources (optional)

An old resume or LinkedIn profile may disagree with your notes. To compare them:

1. In **Career profile**, choose **Add a source** and select Resume, LinkedIn or Note.
2. Give it a label, match it to a role or project, and paste the relevant lines.
3. Choose **Compare sources**, then answer each question. Pick a version, write a correction or skip the claim.
4. Open **Preview notes used for drafting** to see the result.

Good to know:

- Unanswered facts stay out of drafts. An unanswered role heading holds back the whole role.
- Imports are snapshots. LinkedIn does not sync. Reusing a label for the same role replaces the earlier snapshot.
- If a source changes later, a question you already answered can come back.
- Your original notes are kept.

## 4. Create a draft

### In the local browser

1. In **New resume**, paste the posting, add a public link or upload a file. Paste the text if the page needs a login.
2. Select **Match requirements**. This runs on your computer without an AI request and sorts each requirement into direct evidence, related evidence or no evidence found.
3. Choose **Prioritize this requirement** or **Leave this requirement out** where it helps, and add comments.
4. Optionally start from an approved resume, or select **Use my safe list** to reuse wording from resumes you marked safe. An ordinary reference resume only guides style.
5. Open **Settings**, add an OpenCode Go key and select **Test Go key**. Then choose **Generate draft**, or **Generate with feedback** if you added comments.

Generating sends the posting, selected notes and your comments to OpenCode Go. Your separate contact fields are not sent. To avoid a key, draft with a connected AI client instead.

If you work outside engineering, set **Role focus** to **Use job description** and check the matches closely. Matching currently recognizes engineering terms best.

### In an AI client

[Connect your client](ai-clients.md), then ask:

> Open my Pursuit Kit workspace and show which client is connected. Don't change anything.

A `127.0.0.1` address means local files. An `https://` address means the hosted workspace. Then:

> Prepare a resume for this job using my reviewed evidence. Cite one source per bullet, save a draft, list any flagged claims and show me the review link.

## 5. Review and approve

Compare every bullet with the note it cites.

| You want to | Local browser | Hosted, in chat or on the review page |
| --- | --- | --- |
| Correct a bullet | Edit or shorten it | Ask for the change, or edit the text |
| Leave a bullet out | Remove it. You can restore it later. | Ask to hide it |
| Handle a flagged proposal | **Fix proposal** or **Discard proposal** | Discard it, then add supported wording |
| Finish | **Approve resume** | Approve the exact revision you just saw |

Approval freezes that revision. To change it later in the local app, open **History** and choose **Create editable copy**. In a hosted workspace, create a new draft.

## 6. Export

- **Local:** choose **Open printable resume** and save as PDF, or choose **Download Word (.docx)**.
- **Hosted:** ask for "PDF and Word downloads", or use **Print / Save PDF** and **Download Word (.docx)** on the approved resume.

The print page refuses anything longer than two pages, so nothing gets cut off.

Links created in chat work for up to five minutes, and **anyone with the link can open the file**. Ask for a new one if it expires. Always check the contact line, dates, links and page breaks. Word can paginate differently from the PDF.

## Reuse a hosted resume

You can make one approved resume your baseline:

> Set this approved revision as my default for future drafts.

New drafts then copy its contact details, skills and preferred page break. The summary, experience and projects are written fresh for each job. Approving another resume does not change your baseline. Ask to clear it at any time.

## If something goes wrong

| Problem | What to do |
| --- | --- |
| The hosted site is slow to open | Free servers sleep when idle. Wait about a minute and reload. |
| Chat shows the wrong profile | Ask the client to call `open_workspace`, then check whether the address is local or hosted. |
| "The profile changed" or "This draft changed" | Someone, or another tab, saved first. Reload and apply your change again. |
| A draft can't be approved | Resolve flagged proposals, keep at least one bullet, and check that the cited notes still exist. |
| "Your imported facts need review" | Answer the open questions in **Career profile**. |
| "A baseline skill has changed" | Restore the skill in your notes, or replace or clear the baseline. |
| The hosted draft runs past two pages | Shorten or hide lower-priority bullets before approving. |
| The client's connection expired | Start authorization again from the client. |
| The confirmation email is missing | Check the invited address and spam. Then ask the operator to check email delivery. |
| An email link fails | Use only the newest email. Each link works once. |
| You lost your authenticator | Contact the operator. A password reset does not replace it. |

Never paste passwords, codes, email links or download links into a chat or issue.
