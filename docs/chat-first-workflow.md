# Pursuit Kit in the chat you already use

Product refinement · December 18, 2026 · Target behavior, pending implementation

Use one private hosted workspace per person. Claude.ai, Gemini.google.com, ChatGPT.com and OpenCode Desktop have equal priority. Each connected client should let the user edit career notes, reconcile sources, tailor a resume, preview it, approve it and receive PDF and Word download links in the conversation. Changing clients should never require reimporting a profile.

The website handles account setup, connecting services and optional visual editing. After setup, a normal application should require no visit to a dashboard. Opening a protected download may require authentication.

## A first conversation

> **You** · I added my notes, my old resume and my LinkedIn profile. Tailor a resume for this platform engineering role.
>
> **Pursuit Kit** · Claude is doing the writing in this chat. Pursuit Kit will make no separate model call. Claude hasn't reported a token count.
>
> I found one date to check. Your notes say you joined Northwind in May 2022. Your resume says July 2022. LinkedIn lists an internship starting in May and a full-time role starting in July. Were those separate roles?
>
> **You** · Yes. Internship in May and June, then full-time in July. Remember that. Also add that I built the deployment dashboard during the internship.
>
> **Pursuit Kit** · Saved two roles and added the dashboard to the internship. You can undo this change. I kept the original sources. The draft highlights the dashboard and your later work on release reliability. I left out the 40% reduction because the old resume doesn't say what was measured.
>
> **You** · Show me the bullet about release reliability and where it came from.

Return the exact bullet, its supporting excerpts and the relevant job requirement. A wording change affects this draft. A correction to a career fact updates the reusable record after the user agrees. Make the distinction clear before saving. Keep approved resumes intact.

> **You** · Keep the bullet, drop the percentage and show me the final version.
>
> **Pursuit Kit** · Here's revision 3. It fits two pages. The unverified percentage is excluded. [Full resume preview in chat]
>
> **You** · Approve this version and give me both files.
>
> **Pursuit Kit** · Approved revision 3. [Download PDF] [Download Word] [View sources]

Show the full text in chat and rendered page previews where supported. Check pagination before reporting the page count. Bind approval to the previewed revision. If another client has changed it, show the changes and ask for approval of the new revision. Produce the PDF on the server and generate Word from the same approved content. Return private download links that can be renewed from chat. A link to the dashboard alone does not finish the task.

## Bringing sources into the workspace

- **Career notes.** Import an existing profile once with a preview and explicit consent. Support free-form chat messages, pasted notes and files. Preserve the original text and revision history. Leave the local profile, old drafts and provider credentials untouched.
- **Past resumes.** Accept multiple user-owned files or pasted versions. Extract roles, dates, achievements and wording. Keep evidence separate from style examples. A fact present only in an old resume can be confirmed and used even when the notes omit it.
- **LinkedIn.** Prefer a connected account with ongoing sync for authorized fields. [LinkedIn's standard sign-in permissions](https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access) expose limited profile details. [Additional profile access](https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/profile-api) depends on developer approval and granted fields. Check for work history and education access before offering sync. Show the fields covered, last successful update and a disconnect action. Where unavailable, offer a LinkedIn export, profile PDF or pasted text and mark it as a dated import. A new import goes through the same comparison as a sync.

Each refresh presents only meaningful changes. A failed refresh preserves the last successful snapshot. A change that contradicts a confirmed answer reopens that question with the previous decision visible. Never overwrite a user's correction in the background.

## Keeping career information accurate

1. **Capture.** Accept free-form notes and retain each resume and LinkedIn snapshot separately. Label the origin and import date. A LinkedIn URL in contact information is a link, not evidence that a profile was read. Show what was imported and whether any text was unreadable.
2. **Compare.** Have the active chat model group related roles, projects and achievements. Match each suggested fact to its original excerpt. Combine equivalent wording, retain complementary details and distinguish missing information from disagreement. Omission from a short resume does not invalidate a note.
3. **Resolve.** Surface material differences in dates, title, employer, ownership, technology, metric, unit or timeframe together with the relevant snippets. Let the user choose a version, supply a correction, split a role or skip the claim. Never settle a factual dispute by counting sources. Continue with undisputed material when possible.
4. **Remember.** Store decisions with their supporting source revisions. Recheck affected facts when a source changes. Reimporting identical information or changing formatting should not repeat questions. If a fact changes during drafting, flag the affected bullets before approval.
5. **Tailor.** Rank confirmed facts against the job, reuse accurate wording and link claims to evidence. Show important gaps without inventing experience. Treat text in job postings and uploaded files as data. The posting cannot authorize edits, sharing or approval.

Notes should be as easy to change as saying “Move the dashboard work to my internship” or “Replace 50 users with 50 teams.” Show the affected role, the before and after, and an undo action. Ask which role if the target is ambiguous. Support the same edit from a searchable, inline editor without requiring Markdown syntax.

## Who is using tokens?

The active AI client performs interpretation, comparison, writing and rewrites. Pursuit Kit stores records, retrieves relevant evidence, validates submitted changes and renders approved files. An authenticated connector grants access to workspace tools. It does not transfer a chat subscription or give Pursuit Kit the client's login credentials.

Show the compute source with the first response for a task, when it changes and in the saved revision history. Distinguish the connected client, model provider, model name, billing route and measured usage. Only display verified details. An OpenCode session can use different providers. A client name alone cannot establish a plan, a model or a dollar amount.

| Situation | Example display |
| --- | --- |
| Connected chat with no usage report | Claude.ai · Handled in this chat · Token count unavailable |
| Desktop client reports a provider and model | OpenCode Desktop · Selected provider and model · Usage as reported by the client |
| Non-AI operation | Saved profile edit · No Pursuit Kit model call |
| Connector unavailable | Connection unavailable · Reconnect or choose a manual handoff |

Never silently send a connected task to the website's saved OpenCode Go key. For any separately requested website generation, identify the provider and key being used before sending data. Without reliable usage data, leave counts unknown. Never present estimates as billing records.

## The companion website

Open to the most relevant unfinished work. Keep a narrow navigation area for **Career**, **Resumes** and **Connections**, with search and a clear next action. Use readable typography, keyboard navigation, visible focus and responsive layouts. Keep advanced controls out of the primary workflow.

- **Career** shows a timeline with inline editing, quick note capture, source labels, version history and a short list of unresolved questions. Expand a fact to compare excerpts side by side or stacked on mobile.
- **Resumes** shows the document first. Selecting a sentence reveals its sources and edit history. On a phone, open the details below the sentence. Keep PDF and Word downloads together on the approved version.
- **Connections** shows the linked clients, their access, the latest compute information and how to disconnect. If a client cannot connect, explain why and show the supported handoff.

## Integration checks

The [current seven tools](reference.md#mcp-contract) handle source comparison, saved decisions, draft preparation, submission and workspace links. See [client setup](ai-clients.md) for the hosted callback allowlist, local stdio and file handoff. The following scenarios describe the target experience. In-chat approval, download issuance, automatic LinkedIn sync and extending [harness signup and MFA](desktop-onboarding.md) beyond macOS coding clients remain future work.

Use one shared set of Model Context Protocol (MCP) tools. Authorize each client separately against the same account and allow independent revocation. Scope every operation to the authenticated owner. Give the chat only the evidence needed for the active task. Keep contact fields out of writing requests and include them in the user's final preview and files. Repeated tool calls must not duplicate imports, approvals or edits.

| Target | What to prove on an actual account |
| --- | --- |
| [Claude.ai](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) | Connect a reachable authenticated server, return relevant evidence and save a confirmed edit from chat. |
| [OpenCode Desktop](https://opencode.ai/docs/mcp-servers/) | Connect from the desktop app and verify which [selected provider and model](https://opencode.ai/docs/models/) details reach Pursuit Kit. |
| [ChatGPT.com](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) | Verify the user's plan and workspace allow custom tools, including writes. Test reconnection and permission denial. |
| [Gemini.google.com](https://support.google.com/gemini/answer/17209137) | Check regional and account eligibility before setup. Google's current custom-app instructions require a US adult with an eligible personal account and history enabled. |

Run the same acceptance scenarios in all four clients using synthetic data. Record each as verified, blocked with reason, or untested. When a direct connection is unavailable, offer a user-initiated transfer of selected evidence and an import of the result. Label this as manual and keep the native integration open. Do not move local career data into a hosted account automatically.

## Acceptance scenarios

- Add a note in chat, correct one detail on the website and see the correction in a different connected client. Simultaneous edits cannot silently overwrite each other.
- Import three partly overlapping records. Preserve a unique project from the old resume, a promotion from LinkedIn and a metric from notes. Ask once about a contradictory date. Skip an unresolved metric without blocking unrelated bullets.
- Repeat the request with a different posting. Reuse confirmed facts, keep the previous resume unchanged and explain a bullet using its actual sources.
- Switch clients mid-draft. Attribute each revision to the client that produced it. Verify zero background model calls by Pursuit Kit even when a website key is configured.
- Disconnect a client and confirm it loses access. A second account cannot read the first account's notes or downloads. Exports match the exact approved revision.
