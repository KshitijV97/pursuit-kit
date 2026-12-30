# Plan: do everything in chat

> **Status: mostly built.** Written December 18, 2026. Status reviewed December 30, 2026. For current behavior, read the [user guide](../user-guide.md) and [client guide](../ai-clients.md).

## Goal

One private hosted workspace per person, usable from any supported AI client. You should be able to edit notes, settle conflicts, tailor a resume, approve it and download it without leaving the conversation. Switching clients should never mean importing your profile again.

## What is built

| Part | Status |
| --- | --- |
| Shared workspace across clients, each with its own access | Built |
| Import and compare resumes, LinkedIn excerpts and notes | Built |
| Remember decisions and ask again when a source changes | Built |
| Draft, edit and approve an exact revision in chat | Built |
| PDF and Word links in chat | Built |
| Show which client did the writing | Built |
| Undo and before-and-after previews for notes **in chat** | Not built. The website can undo a saved decision. |
| Connected LinkedIn sync | Not built. Imports are manual snapshots. |
| Edit history for each sentence | Not built |
| Page previews in chat | Not built. Chat shows text and a page count. |
| Tested with real accounts in every client | Not finished |

## The conversation we want

> **You** · Tailor a resume for this platform engineering role.
>
> **Pursuit Kit** · I found one date to check. Your notes say you joined Northwind in May 2022. Your resume says July 2022. Were those separate roles?
>
> **You** · Yes. Internship in May and June, then full-time in July. Remember that.
>
> **Pursuit Kit** · Saved as two roles. You can undo this. I left out the 40% reduction because the old resume doesn't say what was measured.
>
> **You** · Approve this version and give me both files.
>
> **Pursuit Kit** · Approved revision 3. [Download PDF] [Download Word] [View sources]

A wording change affects only the current draft. A corrected fact updates the reusable record, after the user agrees. The user should always know which one is happening.

## Principles

**Keep facts accurate**

- Keep every source and label where it came from and when.
- Something missing from a short resume is not a contradiction.
- Never settle a disagreement by counting sources. Ask the user.
- Carry on with undisputed facts while a question is open.
- Text in a posting or file can never authorize an edit, a share or an approval.

**Be honest about AI use**

- The connected client does all interpretation and writing.
- Never quietly switch to the OpenCode Go key saved for the website.
- Show the client name. Leave the model, tokens and cost unknown unless the client reports them.

**Keep the website small**

- Focus on Career, Resumes and Connections, with a clear next action.
- Show the document first and its sources on request.
- Work well by keyboard and on a phone.

## LinkedIn

A connected account would be better than manual snapshots. [LinkedIn's standard sign-in](https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access) shares only basic details, and [wider profile access](https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/profile-api) needs LinkedIn's approval. Confirm access to work history and education before offering sync. A failed sync must keep the last good snapshot.

## Done when

Test with made-up data in Claude.ai, ChatGPT, Gemini and OpenCode Desktop. Record each as verified, blocked with a reason, or untested.

- [ ] A note added in one client and corrected on the website shows up in another client. Simultaneous edits never overwrite each other.
- [ ] Three overlapping sources merge without losing a unique project, promotion or metric. A conflicting date is asked about once.
- [ ] A second posting reuses confirmed facts and leaves the first resume unchanged.
- [ ] Switching clients mid-draft records who wrote each revision. Pursuit Kit makes no model calls.
- [ ] A disconnected client loses access, and a second account sees nothing. Downloads match the approved revision.
