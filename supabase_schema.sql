-- ============================================================
-- Purple Arena — barramento Render <-> máquina local (Supabase)
-- Rodar no SQL Editor do projeto Supabase (gratuito).
-- Acesso SEMPRE por HTTPS REST (PostgREST). Não usar a porta 5432.
-- ============================================================

create table if not exists public.arena_state (
  id integer primary key,
  snapshot jsonb not null,
  updated_at timestamptz not null default now()
);

create table if not exists public.arena_commands (
  id uuid primary key default gen_random_uuid(),
  type text not null,
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'pending',
  result jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Índices para o polling do worker (pending por antiguidade).
create index if not exists arena_commands_pending_idx
  on public.arena_commands (status, created_at);

alter table public.arena_state enable row level security;
alter table public.arena_commands enable row level security;

-- Painel no Render (chave ANON): só lê o estado e insere/lê comandos.
-- Não há policy de UPDATE/DELETE para anon: o painel nunca altera nada.
create policy "anon read state"
  on public.arena_state for select to anon using (true);

create policy "anon insert commands"
  on public.arena_commands for insert to anon with check (true);

create policy "anon read commands"
  on public.arena_commands for select to anon using (true);

-- Worker local (chave SERVICE_ROLE): bypassa RLS por desenho do Supabase,
-- então não precisa de policy. É ele quem faz upsert do estado e marca
-- comandos como done/failed. A SERVICE_KEY fica só no .env local,
-- NUNCA no Render e NUNCA no repositório.
