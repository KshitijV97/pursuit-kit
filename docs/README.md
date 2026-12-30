# Pursuit Kit documentation

[Claude Code and OpenCode handoff, release checks and roadmap](handoff.md)

Start with the outcome you want. The first four guides describe the current implementation. The roadmap describes proposed work.

| Goal | Read |
| --- | --- |
| Sign up with Google or deploy a free multi-user server | [Public access, web chats and plugins](public-google.md) |
| Start from Codex or Claude Code on macOS | [Private harness onboarding](desktop-onboarding.md) |
| Create a private account, reconcile sources and produce a resume | [User guide](user-guide.md) |
| Connect Codex, Claude Code, OpenCode or a browser chat | [Client commands, OAuth and tool permissions](ai-clients.md) |
| Understand redirects, data boundaries and request sequences | [System design and flows](system.md) |
| Change the server, debug a tool call or locate persisted data | [Interface and data reference](reference.md) |
| Understand ranking, reuse and document rendering | [Local generation architecture](architecture.md) |
| Configure Render, Postgres, Supabase and optional Stripe | [Deployment runbook](run-hosted-pilot.md) |
| Run automated tests or validate a deployment | [Verification guide](testing.md) |
| Plan additional onboarding platforms | [Authentication backlog](roadmap.md) |
| Review longer-term product goals | [Chat-first design](chat-first-workflow.md) · [Resume quality](resume-quality-roadmap.md) · [Billing proposal](hosted-billing.md) |

## Choose a workspace

| Capability | Local app and stdio MCP | Hosted workspace |
| --- | --- | --- |
| Storage | Files under the checkout's `.pursuit-kit/` | Supabase Postgres |
| Identity | Trusted processes on your computer | Public Google signup or private account with MFA. Each connection requires consent. |
| Drafting | Client model via MCP or manual handoff. Optional OpenCode Go from the local UI | Client model via remote MCP |
| Career sources | Markdown notes, excerpts and local reference files | Profile and source excerpts |
| Review | Local browser, history and editable copies | Chat or authenticated review page and account history |
| Exports | Approved Word and browser print to PDF | Browser export or temporary PDF and Word links in chat |

There is no automatic sync between these columns. Reusing the same client name or email does not move data. To work against one hosted profile, use the same account and a supported remote connector in each client.
