# How Pursuit Kit generates a resume

The knowledge base is your saved **Career profile**. The app keeps the Markdown notes in `.pursuit-kit/career.md`. The job description guides what to highlight. It never becomes career evidence.

## 1. Build the draft

```mermaid
flowchart LR
    A["Career notes in Markdown"] --> B["Evidence records with source IDs"]
    C["Job description: text, link, or file"] --> D["Extract job text"]
    B --> E["OpenCode Go"]
    D --> E
    F["Optional reference style statistics"] --> E
    H["Approved History and owner-marked safe list"] --> I["Match relevant wording to current notes locally"]
    M["Join imported bullet lines and confirm wording against a note"] --> I
    B --> I
    D --> I
    I --> J["Keep matching bullets verbatim"]
    J -->|"Reserve their evidence IDs"| E
    E --> G["Draft bullets with source IDs and excerpts"]
    J --> K["Assemble new draft"]
    G --> K
```

Each note keeps its role or project heading and a source ID. The app sends the eligible notes, job text, and role focus to OpenCode Go. An optional reference contributes section suggestions and bullet-length statistics. The model returns proposed bullets, the source ID for each one, and a verbatim excerpt from its cited note.

When reuse is enabled, the app scores up to six eligible bullets by shared job terms. It reconstructs wrapped imported bullets. The owner can confirm an imported or edited bullet against a specific career note. A confirmation stores the wording and the note's category, heading, and text. It survives a line move, and an edit or ambiguous match requires confirmation again. An exact match to a unique current note or grounded approved bullet can still be reused automatically. The app sends reserved evidence IDs so the model can write other bullets. It skips the model entirely if reused bullets already represent all eligible evidence. Safe-list text stays local. A reference selected for style contributes only statistics.

## 2. Verify and assemble the draft

```mermaid
flowchart TD
    A["Proposed bullet and source excerpt"] --> B{"Can the app verify the cited note?"}
    B -- "No" --> C["Report an unmatched citation"]
    B -- "Yes" --> D{"Do the numbers and links match?"}
    D -- "No" --> E["Show the evidence problem"]
    D -- "Yes" --> W{"Does the wording pass the language checks?"}
    W -- "No" --> E
    W -- "Yes" --> F["Save verified bullets for review"]
    E --> P["Approval waits for the owner to discard unresolved proposals or create a corrected draft"]
```

If the returned ID is wrong, the app can recover only when the excerpt matches one unique note. Unsupported numbers are shown beside the cited note so you can check the original. The app keeps the wording of reused bullets when a new bullet cites the same record. If Experience or Projects are underrepresented, the app adds selected notes verbatim for review. It sorts Experience by date and attaches the saved titles and links for projects included in the draft. An approved source resume stays intact, and the new draft starts unapproved.

The generation prompt always asks for role-specific, marketable wording grounded in the career notes. It asks for concrete actions and results and for internal jargon to be translated into recognizable engineering terms. Notes marked for confirmation or verification are excluded. The app rejects first-person and common vague or inflated phrasing. For internship, co-op, or student postings, it keeps the newest eligible postsecondary entry even when a generated education proposal fails. Human review still determines whether qualitative wording accurately describes the owner's role and results.

## 3. Review and export

```mermaid
flowchart LR
    A["Draft in Resume history"] --> B["Compare each bullet with its note"]
    B --> C["Approve the resume"]
    C --> D["Open the one- or two-page print preview"]
    D --> E["Save as PDF in the browser"]
```

Pending and approved drafts are stored locally. A PDF is created by the browser when you choose **Save as PDF**. The app checks source references, numbers, and links. You decide whether the wording faithfully describes your work.
