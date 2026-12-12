-- RC-AUTH-001. Keep the existing auth.users -> profiles trigger and self-write policies.
alter table public.profiles enable row level security;
do $$
declare p record;
begin
  for p in select policyname from pg_policies
    where schemaname='public' and tablename='profiles' and cmd='SELECT' and qual='true'
  loop
    execute format('drop policy %I on public.profiles', p.policyname);
  end loop;
end $$;
revoke all on public.profiles from anon, authenticated, public;
grant select, insert, update on public.profiles to authenticated;
create policy profiles_read_own on public.profiles for select to authenticated
  using (id = (select auth.uid()));

create table public.research_canvas_threads (
  thread_id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
  document_id text,
  title text,
  revision bigint not null default -1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index canvas_threads_recent on public.research_canvas_threads(user_id, updated_at desc);
alter table public.research_canvas_threads enable row level security;
revoke all on public.research_canvas_threads from public, anon, authenticated;
grant select, delete on public.research_canvas_threads to authenticated;
grant update (document_id,title,revision,updated_at) on public.research_canvas_threads to authenticated;
create policy own_threads on public.research_canvas_threads to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

-- No caller-supplied identifier. In particular, a known legacy UUID cannot be claimed.
create function public.allocate_canvas_thread() returns uuid
language sql security definer set search_path = ''
as $$
  insert into public.research_canvas_threads(user_id) values (auth.uid()) returning thread_id
$$;
revoke all on function public.allocate_canvas_thread() from public, anon;
grant execute on function public.allocate_canvas_thread() to authenticated;
