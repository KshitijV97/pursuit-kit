# Local resume generation

For the hosted architecture, see [system design](system.md).

Pursuit Kit keeps your career notes, approved resumes, and drafts on your computer. The job posting helps select what to highlight. The career profile supplies the evidence.

## 1. From posting to draft

```mermaid
flowchart LR
    Job["Job posting"] --> Match["Match requirements locally"]
    Notes["Career profile"] --> Match
    Match --> Feedback["Comments and draft actions"]
    Feedback --> Plan["Rank career notes"]
    Approved["Approved resumes and safe list"] --> Plan
    Plan --> Model["OpenCode Go writes additional bullets"]
    Plan --> Reuse["Keep eligible approved wording"]
    Model --> Draft["Save a draft for review"]
    Reuse --> Draft
```

**Match requirements** shows the job brief before drafting and needs no model call. Comments are tied to the exact requirement. Prioritizing moves supporting notes earlier in the draft plan. Omitting removes notes used only for that requirement. **Generate draft** repeats the match against current notes. It sends the job, requirement feedback, a shortlist of eligible notes, and optional style statistics to OpenCode Go. Existing approved wording stays local. Reserved evidence IDs tell the model what is already covered. Drafting can skip the model when approved bullets already cover the evidence and there is no feedback to apply.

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

The preview groups quoted requirements into must-haves, duties, and preferred qualifications. Expand a match to read the career notes that support it. Google Cloud experience can support an Azure requirement as related evidence. The draft emphasizes the actual cloud deployment and tools. The app separately flags eligibility for your review. Matches are suggestions based on the local terms and notes.

## 3. Review and export

```mermaid
stateDiagram-v2
    state "Draft saved" as Draft
    state "Proposals need review" as Flagged
    state "Approved" as Approved
    state "PDF export" as PDF
    state "Word export" as Word
    [*] --> Draft: verified bullets available
    Draft --> Flagged: another proposal fails
    Flagged --> Draft: fix or discard flagged proposals
    Draft --> Draft: edit, shorten, remove, or restore a bullet
    Draft --> Approved: review and approve
    Approved --> PDF: print or save from browser
    Approved --> Word: download editable document
    Approved --> Draft: create a separate editable copy
```

The app checks each proposed bullet's citation, recognized technologies, numbers and what they count, links, and common wording problems. Education and Skills come from the profile. If a proposal fails, use **Fix proposal** to change just that sentence and choose its evidence. Optional shortening sends one bullet and one note to the model, then shows a suggestion you can accept or edit. Other bullets stay saved.

Each saved draft change advances its revision. Approval applies to the exact revision you reviewed. Removed bullets stay available to restore in a draft and stay out of the PDF. An approved resume remains available in History and can be copied into a separate editable draft.

PDF and Word use the same approved run, grouping, and bullet ordering. Word uses native paragraphs, headings, lists, and hyperlinks. An [AI client](ai-clients.md) can also supply cited bullets through the local CLI. The usual validation and browser approval still apply.

Experience is ordered by date. Drafting gives relevant evidence room across two pages and limits each role, project, or hackathon to four bullets. Sparse resumes fit on one page. PDF project titles link to project websites and repository URLs remain visible as text. For student postings, the app preserves the newest eligible postsecondary entry from the profile.
