# Pursuit Kit

Pursuit Kit turns your career notes and a job description into a tailored software engineering or AI platform engineering resume. Review each bullet beside its source, then export the same approved resume as a PDF or editable Word document.

## Features

- **Bring career sources together** — import resumes, LinkedIn snapshots and notes, compare conflicting facts deterministically (no AI requests), and confirm or skip claims.
- **Draft with your own AI or OpenCode Go** — connect Codex, Claude Code or OpenCode, or draft in the local web app with an OpenCode Go key.
- **Review before you export** — compare every bullet with its career source, edit wording, save versions in History, and export PDF or Word (.docx).
- **Reuse approved wording safely** — carry verified bullets forward to new jobs with explicit confirmation.

## Quickstart (local)

Requirements: Git, **Python 3.10+**, a browser, and Poppler's `pdftotext` on PATH for PDF imports (`brew install poppler` on macOS).

```sh
git clone https://github.com/KshitijV97/pursuit-kit.git
cd pursuit-kit
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

On Windows, create the venv with `py -3 -m venv .venv`, then use `.venv\Scripts\python.exe` for the install and run steps. The app opens at [http://127.0.0.1:8765](http://127.0.0.1:8765).

## Privacy

Your career notes, saved drafts, reference resumes and API key live in the Git-ignored `.pursuit-kit/` folder on your machine.

## License

[Apache 2.0](LICENSE)
