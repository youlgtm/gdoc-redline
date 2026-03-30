# Docs Redliner

Docs Redliner is a Google Workspace add-on plus a Python backend that turns Google Docs into redlined suggestion copies by round-tripping through DOCX, applying tracked changes in LibreOffice Writer, and importing the result back into Google Docs.

This repo is intentionally interesting from an engineering perspective: it bridges three document models that do not naturally align perfectly.

- Google Docs selection and add-on APIs
- DOCX as the interchange format
- LibreOffice UNO as the tracked-change authoring engine

## Why this project exists

Public Google Docs APIs do not offer a simple way to programmatically create native suggestions. This project explores a different route:

1. Export a Google Doc as `.docx`
2. Open it in LibreOffice Writer
3. Apply tracked changes through the live document API
4. Import the resulting `.docx` back into Google Docs as a new redlined copy

That makes it possible to support:

- selected-text rewrites
- prompt-driven document redlining
- LLM-assisted suggestions while preserving a human-review workflow

## Architecture

```mermaid
flowchart LR
    A["Google Docs Add-on"] --> B["Drive DOCX export"]
    B --> C["Python backend"]
    C --> D["LibreOffice UNO"]
    C --> E["OpenRouter"]
    D --> F["Tracked diff engine"]
    E --> F
    F --> G["Redlined DOCX"]
    G --> H["Drive import as Google Doc"]
    H --> I["New redlined copy with suggestions"]
```

More detail: [Architecture notes](/Users/diegochui/googledoc-redlining/docs/ARCHITECTURE.md)

## What the repo contains

- [addon/Code.js](/Users/diegochui/googledoc-redlining/addon/Code.js): Google Docs add-on UI and Apps Script orchestration
- [addon/appsscript.json](/Users/diegochui/googledoc-redlining/addon/appsscript.json): add-on manifest and scopes
- [backend/src/server.py](/Users/diegochui/googledoc-redlining/backend/src/server.py): HTTP entrypoint
- [backend/src/libreoffice_redline.py](/Users/diegochui/googledoc-redlining/backend/src/libreoffice_redline.py): range resolution and LibreOffice integration
- [backend/src/tracked_diff.py](/Users/diegochui/googledoc-redlining/backend/src/tracked_diff.py): word-mode tracked diff engine
- [backend/src/openrouter_client.py](/Users/diegochui/googledoc-redlining/backend/src/openrouter_client.py): OpenRouter request/response handling

## Product modes

### Selected-text mode

Highlight text inside a single paragraph, then run `Redline selected text`.

The add-on sends:
- selected text
- paragraph context
- neighboring paragraph context
- the full DOCX export

The backend resolves that range in LibreOffice, rewrites only the selected text, computes a tracked diff, and returns a new redlined copy.

### Prompt mode

Enter a prompt such as `negotiate aggressively on behalf of my client`, then run `Generate prompt-driven redlines`.

The backend selects candidate paragraphs, asks the LLM for rewritten versions, applies tracked changes paragraph by paragraph, and returns a new redlined copy with multiple suggestions.

## Why this is technically interesting

- It uses LibreOffice UNO as the tracked-change authoring engine instead of hand-editing OOXML.
- It uses a word-mode diff engine to apply minimal edits instead of rewriting whole ranges when possible.
- It treats Google Docs as the review surface while using DOCX as the interoperability layer.
- It has to survive real-world mismatch between Google Docs, DOCX, and LibreOffice document models.

## Local development

### Backend

```bash
cd /Users/diegochui/googledoc-redlining/backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python src/server.py
```

Health check:

```bash
curl http://localhost:8080/health
```

Environment variables are documented in [.env.example](/Users/diegochui/googledoc-redlining/.env.example).

### Add-on

1. Create a standalone Apps Script project.
2. Copy [.clasp.json.example](/Users/diegochui/googledoc-redlining/.clasp.json.example) to `.clasp.json` and set the `scriptId`.
3. Run `clasp push`.
4. Create a Google Workspace add-on test deployment for Docs.
5. Install it and open the add-on from the Google Docs side panel.
6. Save a public `https://` backend URL in Settings.

### Repo checks

```bash
cd /Users/diegochui/googledoc-redlining
npm install
python3 -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
make check
make test
make lint
make harness
```

## Quality gates

- Python syntax checks
- backend unit tests
- JavaScript syntax checks
- CI workflow for repeatable validation

See:
- [Integration test checklist](/Users/diegochui/googledoc-redlining/docs/INTEGRATION_TEST_CHECKLIST.md)
- [Limitations and future work](/Users/diegochui/googledoc-redlining/docs/LIMITATIONS_AND_FUTURE_WORK.md)
- [Security notes](/Users/diegochui/googledoc-redlining/SECURITY.md)

## Platform constraints

- Apps Script cannot call `localhost`; the backend must be reachable over public `https://`.
- Generated redlined copies are output-only. They are not stable inputs for repeated Google Docs round-tripping.
- Suggestion fidelity depends on what Google Docs preserves when importing tracked changes from DOCX.
