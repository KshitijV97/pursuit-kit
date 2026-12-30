# Roadmap

What works today and what is planned. The other docs describe current behavior only. Plans live here.

Last reviewed: December 30, 2026.

## Status

| Area | Working today | Still to do |
| --- | --- | --- |
| **Local resumes** | Match, draft, edit, reuse, approve and export | [Measure quality and check exported text](plans/resume-quality-roadmap.md) |
| **Resumes in chat** | Import, compare, draft, edit, approve and download on a hosted workspace | [Undo and change previews in chat, LinkedIn sync](plans/chat-first-workflow.md) |
| **Accounts** | Public Google signup, private signup with an authenticator, Mac onboarding, ready-to-check Pages guide build | [Smoother signup in more clients](#easier-signup), staged [Cloud Run migration](plans/cloud-run-migration.md) |
| **Payments** | Stripe test mode | [Real billing](plans/hosted-billing.md), if there is demand |
| **Directories** | Plugin packages for three coding clients | [Directory listings](#next-steps) |

## Next steps

1. **Send less text to the AI client.** Measure how large tool results are, then page long career reviews and return smaller updates. Reject stale evidence and keep today's tool formats until clients move over. Add a test that fails if the hosted service ever calls a model.
2. **Finish the chat workflow.** Verify approval and expiring links on the live service. Add change previews and undo for career notes. Test revoked access, wrong owners and changed evidence.
3. **Harden the public service.** Add self-service account deletion, usage limits and independent checks that accounts are isolated. Keep the private server's owner check and authenticator.
4. **List it in directories.** Prepare separate submissions for [ChatGPT](https://developers.openai.com/plugins/deploy/submission), [Claude](https://support.claude.com/en/articles/13145358-anthropic-software-directory-policy) and [Gemini](https://developers.google.com/connected-apps/gpc/perform-the-steps). Check each one's current rules first and test with a separate account.
5. **Review running costs.** Measure cold starts, storage and hosting before charging anyone.

## Easier signup

**Goal:** a new user starts in their AI client, proves who they are in a trusted window and returns to the same task. The [Mac harness](desktop-onboarding.md) already does this for Codex and Claude Code on private servers.

Any new client support should:

- use a secure window in the client where possible, or a short browser step
- keep passwords, setup keys, codes and tokens out of prompts, tool results, shell history and logs
- handle first signup, returning users, recovery, denial, expiry, retry and disconnecting
- check the client, permissions and exact return address, and reject reuse by another client
- never let a local connection quietly gain hosted access

## Detailed plans

| Plan | Status |
| --- | --- |
| [Cloudflare Pages and Cloud Run migration](plans/cloud-run-migration.md) | Local M0–M5 implemented and dry-run verified; staging and production operator gates (M6–M7) pending. See [release scripts](../deploy/cloud-run/README.md). |
| [Chat-first workflow](plans/chat-first-workflow.md) | Mostly built |
| [Resume quality](plans/resume-quality-roadmap.md) | Features built, measurement still to do |
| [Hosted billing](plans/hosted-billing.md) | Test mode built, launch undecided |
