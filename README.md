# CMI Study Studio

A private study workspace for the CMI M.Sc. Data Science entrance exam. The bundled syllabus and 2018–2025 papers are the materials supplied with this project. The syllabus is organized into four subjects and three lesson levels per topic. The app labels original practice and past-paper questions and provides source-page links for the latter.

## Start locally

Requires Python 3.11+ and Poppler (`pdftotext`, `pdftoppm`). Tesseract enables OCR for scanned uploads. On macOS these command-line tools are available through Homebrew. The official text PDFs import without OCR.

```sh
cd cmi-studio
python3 app.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and create a personal account. The first sign-in initializes that account’s syllabus and paper library. Each account has its own study records, uploads, and question corrections. The server listens only on loopback by default.

## Study workflows

- Complete a learning activity at each level, attempt practice on the topic, and score at least 80% on its assessment to earn mastery.
- Use Practice for original questions and PYQs for imported papers. When PDF extraction splits notation, use the linked original page. Inspect and correct imported material in Settings.
- Start a timed mock or open a year’s paper to retain original order. Review answer keys after submitting. Grade written solutions against the rubric or official solution. A report with pending written answers is provisional. A withdrawn question is excluded from the score.
- The planner uses the syllabus deadline, weekly hours, daily hours, due revision, and exam date. Manual edits are retained when you regenerate the plan. Activity dates use the workspace timezone.
- AI Tutor opens curated topic quizzes and provides syllabus-grounded explanations. To enable model-generated explanations and original questions, configure `OPENAI_API_KEY` in the server environment. `STUDIO_MODEL` can override the default model. The AI feature sends the query and selected course excerpts to OpenAI. The app labels its generated questions and stores them in the workspace’s original practice library.

## Architecture

The browser calls a same-origin Python WSGI REST API. The API creates a private SQLite database per account, with foreign keys, WAL, versioned initialization and transactional submission. Authentication uses scrypt password hashes and expiring server sessions. Learning content and the original source PDFs are versioned with the application. User uploads and all progress live under `STUDIO_DATA`, which defaults to `runtime/`. Use a persistent volume and back up that directory for long-term use. A single app instance is the supported hosting topology.

| File | Responsibility |
|---|---|
| `app.py` | HTTP routing, authorization, JSON API and original PDF delivery |
| `store.py` | Login, session storage, workspace schema and curriculum initialization |
| `documents.py` | PDF extraction, provenance and admin correction |
| `content.py` | Syllabus-aligned lessons, practice and rubrics |
| `engine.py` | Mastery, scoring, deadlines, progress, revisions and planning |
| `tutor.py` | Retrieval and optional OpenAI integration |
| `static/` | Responsive application and analytics |

## Hosting

The included Dockerfile and Render Blueprint package the same application with Poppler, Tesseract and a persistent disk. On Render, origin checks use the automatically provided `RENDER_EXTERNAL_URL`; set `STUDIO_ORIGIN` to the exact HTTPS origin if you later use a custom domain. The Blueprint generates a private `STUDIO_INVITE` for sign-up and enables secure cookies. It uses a persistent disk on a paid service plan. Keep secrets in the provider’s environment settings. A hosted endpoint requires a connected hosting account and a source repository or build context.

For a small, noncommercial pilot on Alwaysdata's Free plan, follow [the Alwaysdata deployment guide](deploy/alwaysdata/README.md). Bundled papers use a checksum-checked extraction cache, so a new account can initialize without Poppler on the host. When Poppler is unavailable, uploaded searchable PDFs use `pypdf` layout extraction and remain marked for review. OCR of scanned uploads still requires Tesseract and Poppler.
