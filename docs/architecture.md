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
    E --> G["Draft bullets with source IDs and excerpts"]
```

Each note keeps its role or project heading and a source ID. The app sends the eligible notes, job text, and role focus to OpenCode Go. An optional reference contributes section suggestions and bullet-length statistics. The model returns proposed bullets, the source ID for each one, and a verbatim excerpt from its cited note.

## 2. Verify and assemble the draft

```mermaid
flowchart TD
    A["Proposed bullet and source excerpt"] --> B{"Can the app verify the cited note?"}
    B -- "No" --> C["Report an unmatched citation"]
    B -- "Yes" --> D{"Do the numbers and links match?"}
    D -- "No" --> E["Show the evidence problem"]
    D -- "Yes" --> F["Assemble and save a reviewable draft"]
```

If the returned ID is wrong, the app can recover only when the excerpt matches one unique note. Unsupported numbers are shown beside the cited note so you can check the original. If the model omits Experience or Projects that you have recorded, the app adds selected notes verbatim for review. It sorts Experience by date and attaches the saved titles and links for projects included in the draft.

## 3. Review and export

```mermaid
flowchart LR
    A["Draft in Resume history"] --> B["Compare each bullet with its note"]
    B --> C["Approve the resume"]
    C --> D["Open the one- or two-page print preview"]
    D --> E["Save as PDF in the browser"]
```

Pending and approved drafts are stored locally. A PDF is created by the browser when you choose **Save as PDF**. The app checks source references, numbers, and links. You decide whether the wording faithfully describes your work.
