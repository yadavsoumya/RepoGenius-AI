-- RepoGenius AI — Supabase PostgreSQL Schema & Row Level Security (RLS)
-- Run this script in the Supabase SQL Editor before enabling persistence.

create extension if not exists pgcrypto;

-- 1. Projects table
create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  status text not null default 'ready' check (status in ('uploading', 'ready', 'analyzing', 'transformed', 'failed')),
  detected_stack jsonb not null default '{}'::jsonb,
  file_count integer not null default 0,
  original_storage_path text,
  working_storage_path text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_projects_user_updated
  on public.projects (user_id, updated_at desc);

create or replace function public.set_projects_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists trg_projects_updated_at on public.projects;
create trigger trg_projects_updated_at
  before update on public.projects
  for each row execute function public.set_projects_updated_at();

-- 2. Project files metadata table
create table if not exists public.project_files (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  path text not null,
  language text not null default 'plaintext',
  size_bytes bigint not null default 0,
  content_hash text,
  is_sensitive boolean not null default false,
  snapshot_type text not null default 'original' check (snapshot_type in ('original', 'working')),
  created_at timestamptz not null default now(),
  unique (project_id, snapshot_type, path)
);

create index if not exists idx_project_files_project_snapshot
  on public.project_files (project_id, snapshot_type);

-- 3. Tree-sitter dependency edges table
create table if not exists public.dependency_edges (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  source_path text not null,
  target_path text not null,
  import_type text not null default 'internal',
  unique (project_id, source_path, target_path)
);

create index if not exists idx_dependency_edges_project
  on public.dependency_edges (project_id);

-- 4. Gemini AI analysis results cache table
create table if not exists public.ai_analyses (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  file_path text,
  content_hash text,
  analysis_type text not null check (analysis_type in ('file_explanation', 'project_understanding')),
  result jsonb not null,
  created_at timestamptz not null default now()
);

create index if not exists idx_ai_analyses_project_lookup
  on public.ai_analyses (project_id, analysis_type, file_path);

-- 5. Organize / Reconstruct transform plans table
create table if not exists public.transform_plans (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  mode text not null check (mode in ('organize', 'reconstruct')),
  status text not null default 'applied' check (status in ('planned', 'applied', 'reset')),
  plan jsonb not null default '{}'::jsonb,
  diff_summary jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists idx_transform_plans_project
  on public.transform_plans (project_id, created_at desc);

-- ============================================================================
-- STRICT ROW LEVEL SECURITY (RLS)
-- ============================================================================

alter table public.projects enable row level security;
alter table public.project_files enable row level security;
alter table public.dependency_edges enable row level security;
alter table public.ai_analyses enable row level security;
alter table public.transform_plans enable row level security;

-- Projects policies: strict ownership via auth.uid() = user_id
drop policy if exists "projects_select_own" on public.projects;
create policy "projects_select_own" on public.projects
  for select using (auth.uid() = user_id);

drop policy if exists "projects_insert_own" on public.projects;
create policy "projects_insert_own" on public.projects
  for insert with check (auth.uid() = user_id);

drop policy if exists "projects_update_own" on public.projects;
create policy "projects_update_own" on public.projects
  for update using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "projects_delete_own" on public.projects;
create policy "projects_delete_own" on public.projects
  for delete using (auth.uid() = user_id);

-- Child tables: ownership verified through parent public.projects
drop policy if exists "project_files_own_all" on public.project_files;
create policy "project_files_own_all" on public.project_files
  for all
  using (
    exists (
      select 1 from public.projects p
      where p.id = project_files.project_id and p.user_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = project_files.project_id and p.user_id = auth.uid()
    )
  );

drop policy if exists "dependency_edges_own_all" on public.dependency_edges;
create policy "dependency_edges_own_all" on public.dependency_edges
  for all
  using (
    exists (
      select 1 from public.projects p
      where p.id = dependency_edges.project_id and p.user_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = dependency_edges.project_id and p.user_id = auth.uid()
    )
  );

drop policy if exists "ai_analyses_own_all" on public.ai_analyses;
create policy "ai_analyses_own_all" on public.ai_analyses
  for all
  using (
    exists (
      select 1 from public.projects p
      where p.id = ai_analyses.project_id and p.user_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = ai_analyses.project_id and p.user_id = auth.uid()
    )
  );

drop policy if exists "transform_plans_own_all" on public.transform_plans;
create policy "transform_plans_own_all" on public.transform_plans
  for all
  using (
    exists (
      select 1 from public.projects p
      where p.id = transform_plans.project_id and p.user_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = transform_plans.project_id and p.user_id = auth.uid()
    )
  );

-- ============================================================================
-- PRIVATE STORAGE BUCKETS SETUP
-- ============================================================================
-- Create two PRIVATE buckets in Supabase Dashboard -> Storage (or via SQL below):
--   1. repo-uploads  (private: stores original uploaded archives under {user_id}/{project_id}/)
--   2. repo-exports  (private: stores generated export archives under {user_id}/{project_id}/)

insert into storage.buckets (id, name, public)
values ('repo-uploads', 'repo-uploads', false)
on conflict (id) do nothing;

insert into storage.buckets (id, name, public)
values ('repo-exports', 'repo-exports', false)
on conflict (id) do nothing;

drop policy if exists "storage_repo_uploads_own" on storage.objects;
create policy "storage_repo_uploads_own" on storage.objects
  for all
  using (
    bucket_id in ('repo-uploads', 'repo-exports')
    and (storage.foldername(name))[1] = auth.uid()::text
  )
  with check (
    bucket_id in ('repo-uploads', 'repo-exports')
    and (storage.foldername(name))[1] = auth.uid()::text
  );
