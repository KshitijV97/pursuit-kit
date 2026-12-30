# Architecture

Pursuit Kit is a small Python project with two ways to run it. Both use the same rules for reading notes, matching jobs and checking claims.

## The big picture

```mermaid
flowchart TB
    subgraph local["Your computer"]
        B1[Browser] --> A[app.py]
        C1[AI client] -->|stdio| M[local_mcp.py] --> A
        A --> F[(.pursuit-kit files)]
    end
    subgraph hosted["Hosted server"]
        B2[Browser] --> W[hosted/web.py]
        C2[AI client] -->|HTTPS and OAuth| W
        W --> D[(PostgreSQL)]
        W --> S[Supabase Auth]
    end
    A -.->|only when you generate<br/>in the browser| G[OpenCode Go]
```

| | Local | Hosted |
| --- | --- | --- |
| **Server** | Python's built-in HTTP server on `127.0.0.1` | Starlette app, deployed on Render |
| **Storage** | JSON and Markdown files | PostgreSQL in a private schema |
| **AI writing** | Your client or OpenCode Go | Your client only |
| **PDF** | Browser print | ReportLab for chat downloads, browser print on the website |
| **Word** | [`resume_docx.py`](../resume_docx.py) | The same code |

The shared rules live in [`career.py`](../career.py), [`job_match.py`](../job_match.py) and [`app.py`](../app.py). [`chat_tools.py`](../chat_tools.py) defines the tools both MCP connections offer.

## From notes to resume

```mermaid
flowchart TD
    N[Notes and<br/>saved decisions] --> E[Evidence]
    J[Job posting] --> R[Requirements]
    E --> K[Match and rank]
    R --> K
    K --> L[AI writes<br/>cited bullets]
    L --> V{Checks pass?}
    V -->|Yes| D[Draft]
    V -->|No| X[Flagged for you]
    X --> D
    D --> P[You approve]
```

### 1. Collect evidence

Each fact in your notes becomes one evidence record with an ID. Imported resumes and LinkedIn excerpts are compared with the notes first. Facts you haven't settled are left out.

### 2. Match the job

The posting is split into must-haves, duties and preferred qualifications. Each is compared with your evidence using a fixed list of technical terms and shared words. No AI is involved.

| Result | Meaning | Example |
| --- | --- | --- |
| **Direct** | Your notes show this work | The job asks for Python and you built a Python service |
| **Related** | Your notes show transferable work | The job asks for Azure and you worked with Google Cloud |
| **Gap** | Nothing in your notes supports it | It is shown to you and kept out of the resume |

Eligibility questions, such as work authorization, are left for you to confirm. Up to 48 ranked records go to the writer.

### 3. Write

The AI client or OpenCode Go writes bullets, each citing one record. Education comes straight from your profile. Skills usually do too, although a hosted draft with a summary can include its own cited skills.

The local app can also reuse wording from an approved resume or from references on your safe list. It does so only when a current note still supports it.

### 4. Check

Each bullet is rejected or flagged when it:

- cites a note or quote that doesn't exist
- contains a number, link or known technology missing from the note
- uses a number to count something different
- claims leadership when the note describes a supporting role
- uses vague wording

These checks catch common mistakes. They can't prove a sentence is true, so your review still matters.

### 5. Review, approve and export

```mermaid
flowchart LR
    D[Draft] -->|Edit| N[New revision]
    N --> A[Approved]
    D --> A
    A --> E[PDF or Word]
    A -.->|Local app| C[Editable copy]
```

- **Stale edits are refused.** Every edit names the revision it started from.
- **Evidence is checked again at approval.** If a cited note changed, approval stops.
- **Approved resumes never change.**

**Page length.** The browser print page, local or hosted, tries tighter spacing and then refuses a resume longer than two pages. For drafts with a summary or baseline, the hosted service also measures the PDF as you edit and warns if it is too long. That warning does not block approval or the PDF download in chat.

## Who does what in a chat

```mermaid
sequenceDiagram
    actor You
    participant C as AI client
    participant P as Pursuit Kit
    You->>C: Tailor my resume for this job
    C->>P: prepare_resume
    P-->>C: Requirements and evidence
    C->>C: Write the bullets
    C->>P: submit_resume
    P-->>C: Saved draft and flagged claims
    You->>C: Edit, then approve
    C->>P: update_resume, approve_resume
    C->>P: export_resume
    P-->>You: Download link
```

This is the hosted flow. With the local app, you edit, approve and export in the browser.

## Privacy and safety

- The local server only accepts connections from your computer, and its changes need a request token.
- Browser generation sends the posting, selected notes and comments to OpenCode Go. Contact fields stay out of the request.
- Every hosted query is limited to the signed-in owner. The database stores only digests of client tokens.
- Job postings, notes and imported files are treated as data, never as instructions.
- Local and hosted workspaces never copy data to each other.

See [sign-in flows](sign-in-flows.md) for accounts and authorization, and the [reference](reference.md) for exact tools, routes and tables.
