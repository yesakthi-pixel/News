-- Run once in Supabase SQL Editor. Use the service-role key only in GitHub Actions secrets.
create table if not exists public.news_history (
  news_id text primary key,
  published_at timestamptz,
  first_seen timestamptz not null default now(),
  symbol text,
  company text,
  headline text not null,
  description text,
  category text,
  sentiment text,
  impact text,
  priority text,
  source text,
  source_url text,
  sector_impact text,
  order_value text,
  impact_score integer,
  freshness text
);
create index if not exists news_history_published_idx on public.news_history (published_at desc);
create index if not exists news_history_symbol_idx on public.news_history (symbol);
create index if not exists news_history_priority_idx on public.news_history (priority, sentiment);
create table if not exists public.fetch_status (
  id integer primary key,
  last_attempt timestamptz,
  last_success timestamptz,
  rows_seen integer default 0,
  new_source_errors jsonb default '[]'::jsonb,
  worker text
);
-- RLS enabled. Frontend key should be anon/publishable; allow read-only select.
alter table public.news_history enable row level security;
alter table public.fetch_status enable row level security;
drop policy if exists "public read news history" on public.news_history;
create policy "public read news history" on public.news_history for select to anon, authenticated using (true);
drop policy if exists "public read fetch status" on public.fetch_status;
create policy "public read fetch status" on public.fetch_status for select to anon, authenticated using (true);

GRANT SELECT ON public.news_history TO anon, authenticated;
GRANT SELECT ON public.fetch_status TO anon, authenticated;
