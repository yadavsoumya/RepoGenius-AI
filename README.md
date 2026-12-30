# RepoGenius AI

Live demo: https://repogenius-ai.vercel.app (choose Try Without Login). Accounts and saved projects need your own Supabase project, so they are off in the demo.

AI-powered platform for exploring, analyzing, organizing, and reconstructing code repositories using **Tree-sitter AST parsing**, **Google Gemini**, and **Supabase** persistence.

## Features

- **README Claim Check**
  - Import a public repository by URL (`POST /api/projects/import-github`), then check what its README says against its code (`POST /api/projects/{id}/claims`).
  - Each claim is marked Verified, Partly true, Contradicted, Not found or Not enough evidence, with links to the exact lines and a short list of what to fix first.
  - Quotes returned by Gemini are searched for in the real files. Quotes that don't exist are removed, and a verdict left with no proof is downgraded.
  - Accuracy is measured against hand-written labels: `cd backend && python -m eval.run_eval`. On 43 labelled claims from 5 public repositories, two runs on 31 December 2026 (`gemini-3.5-flash-lite`) gave the expected verdict for 37 and 35 claims (86% and 81%). Every claim it marked Verified was right (36 of 36). Four of the five repositories were used while improving the prompt; on the fifth it scored 8 of 10 both times.
  - Limits: it reads code but never runs it, "Not found" means the search did not find it, and the repository needs a README.
- **Safe Repository Upload & Code Explorer**
  - Upload `.zip` archives or multi-file source trees (`POST /api/projects/upload`) with strict path-traversal, symlink, non-regular file, file-count, and zip-bomb protections.
  - Interactive collapsible folder tree with detected languages/frameworks, skipped-noise counts, sensitive-file warnings (`.env`, keys, certificates), and line-numbered syntax preview.
  - All uploaded code is treated strictly as untrusted data and is never executed, imported, or compiled on the server.
- **Deterministic Tree-sitter Code Intelligence**
  - Parses Python, JavaScript/JSX, TypeScript/TSX, and Java source files into ASTs (`tree-sitter`) to extract imports, exports, functions, and classes.
  - Builds directed internal dependency graphs (`dependencies`, `imported_by`, entry points, hub modules, orphan files, and DFS circular dependency chains).
- **Google Gemini AI Insights (Cached & Guarded)**
  - Generates structured architecture overviews (`GET /api/projects/{id}/understanding`) and file-level explanations (`POST /api/projects/{id}/explain-file`) via the official `google-genai` SDK.
  - Blocks sensitive files (`.env`, `*.pem`, `*.key`, etc.) from ever being included in AI prompts, caches responses by SHA-256 content hash, and reports explicit HTTP `503` errors when `GEMINI_API_KEY` is unconfigured.
- **Organize & Reconstruct Modes (Non-Destructive Snapshots)**
  - Generates explicit move and structural-reorganization plans (`organize/plan`, `reconstruct/plan`) for user review before touching disk.
  - Applies approved changes only to an isolated `working/` snapshot while keeping `original/` intact, rewrites relative imports deterministically, displays unified diffs (`GET /api/projects/{id}/diff`), and supports clean reset (`reset-working`).
- **Supabase Auth, PostgreSQL & Private Storage Export**
  - Email/password authentication protecting `/workspace` routes via Supabase Auth JWT validation and per-user ownership checks.
  - Persists project metadata, file hashes, dependency edges, AI analyses, and transform plans in PostgreSQL with Row Level Security (`auth.uid() = user_id`), alongside private `repo-uploads` / `repo-exports` Storage archives and clean `.zip` downloads (`GET /api/projects/{id}/export`).

## Tech Stack

- **Frontend**: React 19, Vite 6, React Router 7, `@supabase/supabase-js`, PrismJS (`prismjs`), Lucide Icons (`lucide-react`)
- **Backend**: FastAPI, Uvicorn, Pydantic Settings (`pydantic-settings`), `tree-sitter` (+ Python, JavaScript, TypeScript, Java grammars), `google-genai`, `supabase`, `PyJWT`
- **Database & Storage**: Supabase PostgreSQL (RLS enabled) + Private Supabase Storage buckets
- **Testing**: `pytest` + `httpx`

## Project Structure

```text
RepoGenius AI/
├── index.html
├── package.json
├── vite.config.js
├── .env.example
├── DEPLOYMENT.md
├── src/
│   ├── App.jsx
│   ├── pages/
│   │   ├── LandingPage.jsx
│   │   ├── AuthPage.jsx
│   │   └── WorkspacePage.jsx
│   ├── components/workspace/
│   ├── lib/
│   └── services/
└── backend/
    ├── .env.example
    ├── requirements.txt
    ├── supabase_schema.sql
    ├── app/
    │   ├── main.py
    │   ├── api/routes/
    │   ├── core/
    │   ├── schemas/
    │   └── services/
    └── tests/
```

## Quick Start (Local Development)

### 1. Supabase Database & Storage Setup

1. Create a project in [Supabase](https://supabase.com/).
2. In the Supabase Dashboard **SQL Editor**, run the full contents of [`backend/supabase_schema.sql`](./backend/supabase_schema.sql).
3. If your database default privileges restrict `service_role` table access on schema `public`, also run:

```sql
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.projects,
  public.project_files,
  public.dependency_edges,
  public.ai_analyses,
  public.transform_plans
TO service_role;
```

4. Confirm in **Storage** that both `repo-uploads` and `repo-exports` exist as **private** (`Public = OFF`) buckets, and ensure Email/Password sign-in is enabled under **Authentication -> Providers -> Email**.

### 2. Configure Environment Variables

Never put `GEMINI_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET` in frontend `VITE_*` variables. Keep secrets strictly inside `backend/.env`.

**Frontend (`.env` from `.env.example`):**

```ini
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
VITE_SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```

**Backend (`backend/.env` from `backend/.env.example`):**

```ini
APP_NAME=RepoGenius AI API
APP_ENV=development
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
MAX_UPLOAD_MB=25
MAX_FILE_COUNT=500
TEMP_WORKSPACE_DIR=./tmp_workspaces

GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
SUPABASE_JWT_SECRET=
```

*(If your frontend dev server uses another port such as `5174`, include that origin in `CORS_ORIGINS` and match `VITE_API_BASE_URL` to your FastAPI port.)*

### 3. Install Dependencies & Run

**Backend (FastAPI):**

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

**Frontend (React + Vite):**

```powershell
npm install
npm run dev
```

Open `http://127.0.0.1:5173/` for the landing page and `/workspace` (authenticated via `/auth`) for repository exploration and AI analysis.

## Running Tests & Production Build

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
npm run build
```

## API Overview

All `/api/projects*` routes require `Authorization: Bearer <supabase_access_token>` and enforce per-project ownership:

- `GET /api/health` & `GET /api/health/config` — Liveness and boolean integration configuration flags (no secrets exposed)
- `GET /api/projects` & `POST /api/projects/upload` — List user projects; upload `.zip` or multiple source files
- `POST /api/projects/import-github` — Import a public GitHub repository by URL
- `POST /api/projects/{project_id}/claims` — Check README claims against the code
- `GET /api/projects/{project_id}/tree` & `GET /api/projects/{project_id}/file` — Folder tree and safe file preview (`auto` / `original` / `working`)
- `DELETE /api/projects/{project_id}` — Delete local workspace plus Supabase Storage archives and database records
- `POST /api/projects/{project_id}/analyze`, `GET .../dependencies`, `GET .../understanding`, `POST .../explain-file` — AST graph & Gemini explanations
- `POST .../organize/plan`, `POST .../organize/apply`, `POST .../reconstruct/plan`, `POST .../reconstruct/apply`, `GET .../diff`, `POST .../reset-working` — Non-destructive code organization and diffs
- `GET /api/projects/{project_id}/export` — Download clean repository `.zip` (optionally including `REPOGENIUS_REPORT.md`)

See [`DEPLOYMENT.md`](./DEPLOYMENT.md) for the full production deployment checklist.
