# How Pursuit Kit generates a resume

Pursuit Kit keeps your career notes, approved resumes, and drafts on your computer. The job posting helps select what to highlight. The career profile supplies the evidence.

## 1. From posting to draft

```mermaid
flowchart LR
    Job["Job posting"] --> Match["Match requirements locally"]
    Notes["Career profile"] --> Match
    Match --> Plan["Rank career notes"]
    Approved["Approved resumes and safe list"] --> Plan
    Plan --> Model["OpenCode Go writes additional bullets"]
    Plan --> Reuse["Keep eligible approved wording"]
    Model --> Draft["Save a draft for review"]
    Reuse --> Draft
```

**Match requirements** shows the job brief before drafting and needs no model call. **Generate draft** repeats the match against current notes. It sends the job, the requirement map, a shortlist of eligible notes, and optional style statistics to OpenCode Go. Existing approved wording stays local. Reserved evidence IDs tell the model what is already covered. If those bullets cover all eligible notes, drafting skips the model call.

Safe-list resumes can provide wording when it matches a unique current note or when you confirm the source. The app joins wrapped import lines before matching. A confirmation survives a note moving to another line. Changed or ambiguous notes require confirmation again.

## 2. Decide how each requirement is covered

```mermaid
flowchart TD
    Quote["Quoted duty or qualification"] --> Direct{"Do career notes show the requested work?"}
    Direct -->|Yes| Supported["Direct evidence"]
    Direct -->|No| Related{"Do career notes show transferable work?"}
    Related -->|Yes| Transferable["Related evidence"]
    Related -->|No| Gap["No evidence found"]
```

The preview groups quoted requirements into must-haves, duties, and preferred qualifications. Expand a match to read the career notes that support it. For example, Python deployment work can be relevant to a Rust role, but the draft can claim only the work you actually did. The app leaves unsupported requirements visible separately and asks you to check eligibility yourself. Matches are suggestions based on the local terms and notes.

## 3. Review and export

```mermaid
stateDiagram-v2
    state "Draft saved" as Draft
    state "Proposals need review" as Flagged
    state "Approved" as Approved
    state "PDF export" as PDF
    [*] --> Draft: verified bullets available
    Draft --> Flagged: another proposal fails
    Flagged --> Draft: discard flagged proposals
    Draft --> Approved: review and approve
    Approved --> PDF: print or save from browser
```

The app checks each proposed bullet's citation, recognized technologies, numbers and what they count, links, and common wording problems. It flags clear mismatches in ownership. If one proposal fails, the saved draft keeps the bullets that passed, and approval waits until you resolve or discard the unresolved proposals. You can correct the career notes and create a new draft at any point. Read each retained bullet against what you actually did. A matching source cannot settle every nuance of attribution.

Experience is ordered by date. Approved project titles and links carry through to the one- or two-page PDF. For student postings, the app preserves the newest eligible postsecondary entry from the profile.
