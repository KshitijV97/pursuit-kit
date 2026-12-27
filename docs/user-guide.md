# From first visit to approved resume

## Start privately

**Codex or Claude Code on macOS.** Ask `pursuit-kit-harness` to start onboarding. Follow the [desktop guide](desktop-onboarding.md) to complete signup, MFA and profile setup.

**Hosted browser.** Open `https://YOUR-HOST/sign-up` on a deployment configured for private signup. Use your invited email and a password of at least 12 characters. Open the newest confirmation email, then sign in with that password. On first sign-in, add the QR code or manual key to your authenticator app and enter its six-digit code. Future sign-ins use the enrolled authenticator. Keep the enrollment key and passwords out of chat. The private deployment skips checkout. Google appears only when configured.

**Local.** Follow [Clone and start](../README.md#clone-and-start) or use the [local MCP commands](ai-clients.md#codex-and-claude-code). Open the local workspace link. Local use requires no hosted login. A root-level Markdown file is not automatically imported. Save the content you want under **Career profile**.

## Build one evidence base

1. Save your name, contact details, optional links and Markdown notes. Start with a heading per role or project and one factual bullet per line. See the [example](../README.md#career-notes-example).
2. Choose **Add a source**. Select Resume, LinkedIn or Note, give the snapshot a stable label and select a matching role or create a group. Paste relevant excerpts. Remove unnecessary personal details. LinkedIn is a manual snapshot. Reusing the label in the same group and source type refreshes that snapshot.
3. Compare titles, dates, responsibility, quantities and units. If two sentences describe the same claim, pair them. Select a supported version, write a correction or explicitly skip it. An omission alone need not be a conflict.
4. Review the drafting preview. A disputed heading can exclude a whole role. Changed evidence can reopen a saved answer. Reload before applying a change if someone edited the profile in another tab or client.
5. For hosted chat access to all notes and excerpts, check the connected-app permission in **Career profile** and save. The separate resume permission lets connected clients retrieve matched evidence even with full career editing off. Disconnect a client to revoke its access.

Use **Courses** for training and **Certifications** for credentials. In combined skills notes, put a divider such as `**Certifications**` on its own line. Entries from LinkedIn Learning, Coursera and Udemy in the skills section become optional course evidence. They no longer take up either of the two automatically selected skill entries.

If your notes say you migrated three services and a resume says five, ask the client to show the two quotes. If you owned three of the team's five migrations, save that distinction. If a newer snapshot says six, check the question again before reusing the result.

## Work in the client

Connect using [the client guide](ai-clients.md). Start with a read-only check.

> Call open_workspace. Show the workspace URL, client label and inference source. Do not import or modify anything.

Confirm the location. A loopback URL means local files. An HTTPS deployment URL means hosted data. Then try these instructions with your own sources and posting.

> Review my career evidence. Compare these resume and LinkedIn excerpts with the matching role. Show the original wording and ask before replacing sources or resolving a conflict.

> Prepare a resume for this job description using the reviewed evidence. Write each bullet in this chat and cite one exact source. Submit a draft, list flagged claims, and show me the review link.

The client provides inference. Zero Pursuit Kit model calls still allows the AI provider to count usage. Check the client's usage screen for actual cost and tokens. The local website's Generate and optional shortening actions can use a separate provider key.

## Review and export

For a hosted resume, [review and edit directly in chat](ai-clients.md#review-a-hosted-resume-in-chat). You can also open the returned review link. Check every claim, its citation and the job fit. Save edits before approval. Correct unsupported wording or discard flagged proposals, then approve the current version. If the source changed, refresh the evidence and draft again as needed. Download Word or use Print / Save PDF and check pagination. Hosted users can request both files in chat after approval. The independent local workspace uses browser approval.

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
