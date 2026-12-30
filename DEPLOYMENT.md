# RepoGenius AI — Setup & Deployment Guide

This guide covers configuring **Supabase** (PostgreSQL + Auth + Storage), environment variables, local development, verification tests, and production hardening for RepoGenius AI.

---

## 1. Supabase Database & Storage Setup

1. Create a project in [Supabase](https://supabase.com/).
2. Open **SQL Editor** in your Supabase Dashboard and execute the full contents of:
   - [`backend/supabase_schema.sql`](./backend/supabase_schema.sql)

   This creates:
   - **Tables** with strict Row Level Security (`auth.uid() = user_id`):
     - `public.projects`
     - `public.project_files`
     - `public.dependency_edges`
     - `public.ai_analyses`
     - `public.transform_plans`
   - **Updated-timestamp trigger** on `public.projects` (`set_projects_updated_at`).
   - **Private Storage buckets**:
     - `repo-uploads` (original ZIP archives under `{user_id}/{project_id}/`)
     - `repo-exports` (generated export ZIP archives under `{user_id}/{project_id}/`)
     - Plus RLS policies on `storage.objects` scoped to `(storage.foldername(name))[1] = auth.uid()::text`.

3. Open **Storage** in the Supabase Dashboard and verify both `repo-uploads` and `repo-exports` exist and have **Public = OFF (Private)**.
4. Open **Authentication -> Providers -> Email** and enable Email/Password sign-in (and confirm your redirect URLs under **Authentication -> URL Configuration** match your frontend origin, e.g. `http://127.0.0.1:5173` in dev or `https://app.yourdomain.com` in production).

---

## 2. Environment Variables

> **Security Warning:** Never place `GEMINI_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET` in frontend `.env` files or any `VITE_*` variable. Secrets stay strictly inside `backend/.env`.

### Frontend (`.env` in repository root)

Copy `.env.example` to `.env` and fill in your values:

```ini
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
VITE_SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
```

### Backend (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` and fill in your values:

```ini
APP_NAME=RepoGenius AI API
APP_ENV=development

# Comma-separated allowed browser origins
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Upload & workspace guardrails
MAX_UPLOAD_MB=25
MAX_FILE_COUNT=500
TEMP_WORKSPACE_DIR=./tmp_workspaces

# Google Gemini API (required for AI understanding, file explanations, Organize & Reconstruct plans)
GEMINI_API_KEY=YOUR_GEMINI_API_KEY
GEMINI_MODEL=gemini-3.5-flash-lite

# Supabase backend credentials
# Copy JWT Secret from Supabase Dashboard -> Project Settings -> API -> JWT Settings
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_KEY
SUPABASE_SERVICE_ROLE_KEY=YOUR_SUPABASE_SERVICE_ROLE_KEY
SUPABASE_JWT_SECRET=YOUR_SUPABASE_JWT_SECRET
```

Notes:
- `/api/health/config` reports boolean flags (`gemini_configured`, `supabase_configured`, etc.) without ever exposing secret values.
- If `GEMINI_API_KEY` is omitted, deterministic Tree-sitter parsing, dependency graphs, manual snapshot transforms, and ZIP export still work, while AI endpoints honestly return HTTP `503`.
- If `SUPABASE_JWT_SECRET` (or `SUPABASE_URL` + keys) is omitted, protected backend routes fail closed with HTTP `401` / `503`, and the frontend `/workspace` AuthGate prompts for valid Supabase setup.

---

## 3. Running Locally

### Backend (FastAPI)

From the repository root (PowerShell):

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

### Frontend (React + Vite)

```powershell
npm install
npm run dev
```

Visit `http://127.0.0.1:5173/`. The landing page lives at `/` without requiring login; clicking into `/workspace` presents Supabase authentication via `AuthGate`.

### Running Tests & Build Verification

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
npm run build
```

---

## 4. Production Deployment Checklist

- **HTTPS everywhere**: Serve both frontend and FastAPI API over TLS (`https://`) and update `VITE_API_BASE_URL` accordingly.
- **Strict CORS**: Set `APP_ENV=production` and restrict `CORS_ORIGINS` strictly to your deployed frontend domain(s) — never `*`.
- **Upload limits & timeouts**: Configure your reverse proxy (Nginx, Caddy, Cloud Run, Render, etc.) `client_max_body_size` to match `MAX_UPLOAD_MB` (default `25m`) and allow sufficient request timeouts for Gemini analysis calls.
- **Rate limiting**: Apply IP/user rate limiting at your gateway/edge proxy on `/api/projects/upload`, `/api/projects/*/explain-file`, `/api/projects/*/organize/plan`, and `/api/projects/*/reconstruct/plan` to prevent abuse and API quota exhaustion.
- **Workspace storage hygiene**: `TEMP_WORKSPACE_DIR` holds transient extracted sandboxes; mount ephemeral fast storage and configure periodic cleanup of stale temp directories while persistent project history and archives live in Supabase PostgreSQL and private Storage buckets.
- **Secrets management**: Inject `backend/.env` values via your host's encrypted secret manager (never commit `.env` or `backend/.env` — both are excluded by `.gitignore`).
- **Bucket & RLS verification**: Confirm `repo-uploads` and `repo-exports` remain private buckets and that RLS stays enabled on all five `public.*` tables before opening traffic.
