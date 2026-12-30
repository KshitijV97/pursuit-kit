# From first visit to approved resume

## Start with Google

On a [public deployment](public-google.md), open the operator's `/connect` page or register its `/mcp` endpoint in your AI client. Sign in with Google, enter your resume name and choose whether to allow imports from chat. Follow the steps below for your career evidence and resume.

## Start privately

**Codex or Claude Code on macOS.** Ask `pursuit-kit-harness` to start onboarding. Follow the [desktop guide](desktop-onboarding.md) to complete signup, MFA and profile setup.

**Hosted browser.** Open `https://YOUR-HOST/sign-up` on a deployment configured for private signup. Use your invited email and a password of at least 12 characters. Open the newest confirmation link, then sign in with that password if asked. If you started from a coding client, use the same browser so the connection can continue. On first sign-in, add the QR code or manual key to your authenticator app and enter its six-digit code. Future sign-ins use the enrolled authenticator. Keep the enrollment key and passwords out of chat. The private deployment skips checkout. Google appears only when configured.

**Local.** Follow [Clone and start](../README.md#clone-and-start) or use the [local MCP commands](ai-clients.md#local-stdio-alternative). For an existing checkout with dependencies installed, run `.venv/bin/python app.py` from the repository root on macOS or Linux and open [the local workspace](http://127.0.0.1:8765). Local use requires no hosted login. A root-level Markdown file is not automatically imported. Save the content you want under **Career profile**.

## Build one evidence base

1. Save your name, contact details, optional links and Markdown notes. Start with a heading per role or project and one factual bullet per line. Use the example below as a format guide.
2. Choose **Add a source**. Select Resume, LinkedIn or Note, give the snapshot a stable label and select a matching role or create a group. Paste relevant excerpts. Remove unnecessary personal details. LinkedIn is a manual snapshot. Reusing the label in the same group and source type refreshes that snapshot.
3. Compare titles, dates, responsibility, quantities and units. If two sentences describe the same claim, pair them. Select a supported version, write a correction or explicitly skip it. An omission alone need not be a conflict.
4. Review the drafting preview. A disputed heading can exclude a whole role. Changed evidence can reopen a saved answer. Reload before applying a change if someone edited the profile in another tab or client.
5. For hosted chat access to all notes and excerpts, check the connected-app permission in **Career profile** and save. The separate resume permission lets connected clients retrieve matched evidence even with full career editing off. Disconnect a client to revoke its access.

Use **Courses** for training and **Certifications** for credentials. In combined skills notes, put a divider such as `**Certifications**` on its own line. Entries from LinkedIn Learning, Coursera and Udemy in the skills section become optional course evidence. They no longer take up either of the two automatically selected skill entries.

If your notes say you migrated three services and a resume says five, ask the client to show the two quotes. If you owned three of the team's five migrations, save that distinction. If a newer snapshot says six, check the question again before reusing the result.

### Example career notes

Use fictional data in a test workspace. In a real profile, replace every example with your own experience. Keep existing notes when adding a new role.

```markdown
# Work experience
## Software Engineer at Example
- Built a scheduler for 3 services using Python.
- Added failure alerts to the deployment dashboard.

# Skills
- Python and SQL
```

For a job asking for Python infrastructure experience, a supported bullet is “Built a Python scheduler for 3 services.” A claim about reducing downtime would need additional evidence. The [README example](../README.md#career-notes-example) also covers projects and education.

## Draft in the local browser

1. In **Career profile**, enter your name and original notes and select **Save profile**. Return to **New resume**. Paste the posting, provide a public link or upload a text-based file. Paste the text if the page needs a login.
2. Select **Match requirements**. Read the source under each match and review gaps. Choose **Prioritize this requirement** or **Leave this requirement out** where needed. This preview works without a model key.
3. For a first draft, keep **Start from career notes**. Later, choose an approved resume or select **Use my safe list** for eligible wording. A reference resume alone guides style.
4. For website generation, open **Settings**, enter your OpenCode Go key, choose **Save settings** and **Test Go key**. Generation can send the job, selected notes and comments to the provider. To write with a connected client instead, follow the chat steps below.
5. Select **Generate draft** or **Generate with feedback**. Check each citation. Use **Fix proposal** to repair a flagged sentence or discard unsupported wording. Save changes before choosing **Approve resume**.
6. Choose **Open printable resume** and save as PDF in the print dialog, or choose **Download Word (.docx)**. Check the contact line, dates, page breaks and links. To change an approved resume later, open **History** and select **Create editable copy**.

## Work in the client

Connect using [the client guide](ai-clients.md). Start with a read-only check.

> Call open_workspace. Show the workspace URL, client label and inference source. Do not import or modify anything.

Confirm the location. A loopback URL means local files. An HTTPS deployment URL means hosted data. Then try these instructions with your own sources and posting.

> Review my career evidence. Compare these resume and LinkedIn excerpts with the matching role. Show the original wording and ask before replacing sources or resolving a conflict.

> Prepare a resume for this job description using the reviewed evidence. Write each bullet in this chat and cite one exact source. Submit a draft, list flagged claims, and show me the review link.

The client provides inference. Zero Pursuit Kit model calls still allows the AI provider to count usage. Check the client's usage screen for actual cost and tokens. The local website's Generate and optional shortening actions can use a separate provider key.

## Review and export

For a hosted resume, [review and edit directly in chat](ai-clients.md#review-a-hosted-resume-in-chat). You can also open the returned review link. Check every claim, its citation and the job fit. Save edits before approval. Correct unsupported wording or discard flagged proposals, then approve the current version. If the source changed, refresh the evidence and draft again as needed. Download Word or use Print / Save PDF and check pagination. Hosted users can request both files in chat after approval. The independent local workspace uses browser approval.

### Reuse a hosted resume

Ask the client to list saved resumes and show your current default. After reviewing the approved version you want, give a separate instruction.

> Set this approved revision as my default for future drafts. Show which resume you selected.

New hosted drafts inherit contact details, active skills and the preferred page break when it fits. Check the contact line before approving. Write a fresh summary, experience and projects for the new job. Approving another resume leaves the default unchanged. Ask to clear the default to return to profile settings without changing saved resumes.

Keep download links private. Anyone with a valid link can open the file for up to five minutes. Request a fresh link for the same approved revision if it expires.

## If something goes wrong

| Symptom | Next action |
| --- | --- |
| A Render address appears | Check the exact hostname against your deployment. See [redirects](system.md#where-the-browser-goes). |
| Confirmation email missing | Check the invited address, spam and recent sends. The generic screen cannot prove delivery. An operator can inspect Supabase Auth logs, SMTP eligibility and quotas. |
| Old setup link fails | For first registration use `/sign-up`. For an existing account use Forgot password and the latest link. Do not share links or codes. |
| Lost authenticator | Contact the operator for identity recovery. Password reset alone cannot replace an enrolled factor. |
| Form rejected or expired | Reopen the form on its original site. Avoid stale tabs. Check the configured origin and forwarded HTTPS host. |
| Chat shows the wrong profile | Call `open_workspace` and check whether the client launched stdio or connected to HTTPS. |
| Access denied or connection expired | Sign in again, verify the authenticator, restart authorization in the client and check the exact callback. |
| Draft cannot be approved | Reopen the latest revision, keep a supported bullet, clear flags and verify current evidence. |
| A baseline skill changed | Verify the skill in your current notes, then restore accurate evidence, replace the default or ask the client to clear it. |
| The hosted layout warns about overflow | Shorten or hide lower-priority bullets before approval. Review the exported PDF and Word document separately. |
