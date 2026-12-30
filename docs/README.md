# Pursuit Kit documentation

Pursuit Kit turns your career notes and a job posting into a tailored resume. Every bullet points back to a note you wrote, and nothing is final until you approve it.

## Find the right page

**I want to make a resume**

| Goal | Read |
| --- | --- |
| Go from career notes to a finished resume | [User guide](user-guide.md) |
| Use Pursuit Kit from Codex, Claude, ChatGPT or another AI client | [Connect an AI client](ai-clients.md) |
| Sign up for an email-based workspace from a Mac without using the website | [Desktop onboarding](desktop-onboarding.md) |

**I want to run or change it**

| Goal | Read |
| --- | --- |
| Understand how the pieces fit together | [Architecture](architecture.md) |
| Follow signup, login, recovery and client authorization | [Sign-in flows](sign-in-flows.md) |
| Look up a tool, route, table, limit or setting | [Reference](reference.md) |
| Host it for yourself or other people | [Deployment](deployment.md) |
| Run the tests or understand CI | [Testing](testing.md) |
| Pick up development, by hand or with a coding agent | [Developer handoff](handoff.md) |
| See what is planned | [Roadmap](roadmap.md) |

## Which version should I use?

There are two workspaces. They share the same matching and evidence rules but **never sync with each other**.

```mermaid
flowchart TD
    Q{"Where should your<br/>notes be stored?"}
    Q -->|On my computer| L["Local app"]
    Q -->|Online, shared by<br/>several AI clients| H["Hosted workspace"]
    L --> L1["Follow Clone and start<br/>in the main README"]
    H --> H1["Connect an AI client<br/>and sign in"]
```

| | Local app | Hosted workspace |
| --- | --- | --- |
| **Where data lives** | `.pursuit-kit/` in your checkout | PostgreSQL on the server |
| **Sign-in** | None. It only listens on your computer. | Google on the public service. Email, password and authenticator app on email signup and private servers. |
| **Who writes the draft** | Your AI client, or OpenCode Go from the browser | Your AI client |
| **Where you approve** | Browser | Chat or browser |
| **Downloads** | Word, and PDF through the print dialog | The same, plus temporary PDF and Word links in chat |

To start locally, follow [Clone and start](../README.md#clone-and-start). To start online, [connect an AI client](ai-clients.md).

## Words used in these docs

| Term | Meaning |
| --- | --- |
| **Career notes** | Your own record of roles, projects and skills, written in Markdown |
| **Evidence** | One line from your notes that can support a resume bullet |
| **Draft** | A saved resume you can still edit. Each saved change gets a new revision number. |
| **Approved resume** | A frozen revision that can be exported |
| **Flagged proposal** | A suggested bullet that failed a check and needs your attention |
| **Baseline** | An approved hosted resume that new drafts copy contact details and skills from |
| **MCP** | Model Context Protocol, the standard AI clients use to call Pursuit Kit's tools |
