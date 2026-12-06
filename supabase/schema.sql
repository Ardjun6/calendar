begin;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text unique not null check (email = lower(email))
);

create table if not exists public.calendars (
  id uuid primary key default gen_random_uuid(),
  owner uuid not null references public.profiles(id) on delete cascade,
  name text not null,
  color text not null,
  created_at timestamptz default now()
);

create table if not exists public.calendar_members (
  calendar_id uuid references public.calendars(id) on delete cascade,
  user_id uuid references public.profiles(id) on delete cascade,
  role text not null check (role in ('viewer', 'editor')),
  primary key (calendar_id, user_id)
);

create table if not exists public.events (
  id uuid primary key default gen_random_uuid(),
  calendar_id uuid not null references public.calendars(id) on delete cascade,
  created_by uuid default auth.uid(),
  title text not null,
  start_at timestamptz not null,
  end_at timestamptz not null,
  all_day boolean not null default false,
  location text,
  description text,
  rrule jsonb,
  exdates text[] default '{}',
  reminders int[] default '{10}',
  ics_uid text,
  updated_at timestamptz default now()
);

create table if not exists public.event_guests (
  event_id uuid references public.events(id) on delete cascade,
  email text check (email = lower(email)),
  status text not null default 'needsAction'
    check (status in ('needsAction', 'accepted', 'declined', 'tentative')),
  primary key (event_id, email)
);

create or replace function public.calendar_create_profile()
returns trigger language plpgsql security definer set search_path = ''
as $$
begin
  insert into public.profiles (id, email) values (new.id, lower(new.email));
  insert into public.calendars (owner, name, color)
  values (new.id, 'Mijn agenda', '#1a73e8');
  return new;
end;
$$;

drop trigger if exists calendar_create_profile on auth.users;
create trigger calendar_create_profile
after insert on auth.users for each row execute function public.calendar_create_profile();

create or replace function public.can_read_calendar(cid uuid)
returns boolean language sql stable security definer set search_path = ''
as $$
  select exists (select 1 from public.calendars where id = cid and owner = auth.uid())
      or exists (select 1 from public.calendar_members where calendar_id = cid and user_id = auth.uid());
$$;

create or replace function public.can_write_calendar(cid uuid)
returns boolean language sql stable security definer set search_path = ''
as $$
  select exists (select 1 from public.calendars where id = cid and owner = auth.uid())
      or exists (
        select 1 from public.calendar_members
        where calendar_id = cid and user_id = auth.uid() and role = 'editor'
      );
$$;

create or replace function public.calendar_is_event_guest(eid uuid)
returns boolean language sql stable security definer set search_path = ''
as $$
  select exists (
    select 1 from public.event_guests
    where event_id = eid and email = lower(auth.jwt()->>'email')
  );
$$;

alter table public.profiles enable row level security;
alter table public.calendars enable row level security;
alter table public.calendar_members enable row level security;
alter table public.events enable row level security;
alter table public.event_guests enable row level security;

drop policy if exists profiles_read on public.profiles;
create policy profiles_read on public.profiles for select to authenticated using (true);
drop policy if exists profiles_update on public.profiles;
create policy profiles_update on public.profiles for update to authenticated
using (id = auth.uid()) with check (id = auth.uid());

drop policy if exists calendars_read on public.calendars;
create policy calendars_read on public.calendars for select to authenticated using (owner = auth.uid() or public.can_read_calendar(id));
drop policy if exists calendars_insert on public.calendars;
create policy calendars_insert on public.calendars for insert to authenticated with check (owner = auth.uid());
drop policy if exists calendars_update on public.calendars;
create policy calendars_update on public.calendars for update to authenticated
using (public.can_write_calendar(id)) with check (public.can_write_calendar(id));
drop policy if exists calendars_delete on public.calendars;
create policy calendars_delete on public.calendars for delete to authenticated using (owner = auth.uid());

drop policy if exists calendar_members_read on public.calendar_members;
create policy calendar_members_read on public.calendar_members for select to authenticated
using (public.can_read_calendar(calendar_id));

drop policy if exists events_read on public.events;
create policy events_read on public.events for select to authenticated
using (public.can_read_calendar(calendar_id) or public.calendar_is_event_guest(id));
drop policy if exists events_insert on public.events;
create policy events_insert on public.events for insert to authenticated
with check (public.can_write_calendar(calendar_id));
drop policy if exists events_update on public.events;
create policy events_update on public.events for update to authenticated
using (public.can_write_calendar(calendar_id)) with check (public.can_write_calendar(calendar_id));
drop policy if exists events_delete on public.events;
create policy events_delete on public.events for delete to authenticated
using (public.can_write_calendar(calendar_id));

drop policy if exists event_guests_read on public.event_guests;
create policy event_guests_read on public.event_guests for select to authenticated
using (exists (select 1 from public.events where id = event_id));
drop policy if exists event_guests_insert on public.event_guests;
create policy event_guests_insert on public.event_guests for insert to authenticated
with check (exists (select 1 from public.events where id = event_id and public.can_write_calendar(calendar_id)));
drop policy if exists event_guests_delete on public.event_guests;
create policy event_guests_delete on public.event_guests for delete to authenticated
using (exists (select 1 from public.events where id = event_id and public.can_write_calendar(calendar_id)));
drop policy if exists event_guests_respond on public.event_guests;
create policy event_guests_respond on public.event_guests for update to authenticated
using (email = lower(auth.jwt()->>'email')) with check (email = lower(auth.jwt()->>'email'));

create or replace function public.share_calendar(cal uuid, member_email text, member_role text)
returns void language plpgsql security definer set search_path = ''
as $$
declare
  member_id uuid;
begin
  if not exists (select 1 from public.calendars where id = cal and owner = auth.uid()) then
    raise exception 'Alleen de eigenaar kan deze agenda delen' using errcode = '42501';
  end if;
  select id into member_id from public.profiles where email = lower(member_email);
  if member_id is null then
    raise exception 'Geen account met dit e-mailadres';
  end if;
  if member_id = auth.uid() then
    return;
  end if;
  insert into public.calendar_members (calendar_id, user_id, role)
  values (cal, member_id, member_role)
  on conflict (calendar_id, user_id) do update set role = excluded.role;
end;
$$;

create or replace function public.unshare_calendar(cal uuid, member_email text)
returns void language plpgsql security definer set search_path = ''
as $$
begin
  if not exists (select 1 from public.calendars where id = cal and owner = auth.uid()) then
    raise exception 'Alleen de eigenaar kan het delen van deze agenda stoppen' using errcode = '42501';
  end if;
  delete from public.calendar_members
  where calendar_id = cal and user_id = (select id from public.profiles where email = lower(member_email));
end;
$$;

revoke all on public.profiles, public.calendars, public.calendar_members, public.events, public.event_guests
from public, anon, authenticated;
grant select on public.profiles, public.calendars, public.calendar_members, public.events, public.event_guests
to authenticated;
grant update (email) on public.profiles to authenticated;
grant insert, delete on public.calendars, public.events, public.event_guests to authenticated;
grant update (name, color) on public.calendars to authenticated;
-- PostgREST includes the primary key in the ON CONFLICT update on an upsert.
grant update (id, calendar_id, title, start_at, end_at, all_day, location, description, rrule, exdates, reminders, ics_uid)
on public.events to authenticated;
grant update (status) on public.event_guests to authenticated;

revoke all on function public.calendar_create_profile() from public, anon, authenticated;
revoke all on function public.can_read_calendar(uuid), public.can_write_calendar(uuid),
  public.calendar_is_event_guest(uuid), public.share_calendar(uuid, text, text), public.unshare_calendar(uuid, text)
from public, anon, authenticated;
grant execute on function public.can_read_calendar(uuid), public.can_write_calendar(uuid),
  public.calendar_is_event_guest(uuid), public.share_calendar(uuid, text, text), public.unshare_calendar(uuid, text)
to authenticated;

-- Public read-only link: the owner turns it on per calendar; anyone with the
-- token sees the calendar's events (without guests) through public_calendar().
alter table public.calendars add column if not exists public_token uuid unique;

create or replace function public.set_calendar_public(cal uuid, enabled boolean)
returns uuid language plpgsql security definer set search_path = ''
as $$
declare
  token uuid;
begin
  if not exists (select 1 from public.calendars where id = cal and owner = auth.uid()) then
    raise exception 'Alleen de eigenaar kan een openbare link maken' using errcode = '42501';
  end if;
  update public.calendars
  set public_token = case when enabled then coalesce(public_token, gen_random_uuid()) end
  where id = cal
  returning public_token into token;
  return token;
end;
$$;

create or replace function public.public_calendar(token uuid)
returns jsonb language sql stable security definer set search_path = ''
as $$
  select jsonb_build_object(
    'id', c.id, 'name', c.name, 'color', c.color,
    'events', coalesce((
      select jsonb_agg(jsonb_build_object(
        'id', e.id, 'calendar_id', e.calendar_id, 'title', e.title, 'start_at', e.start_at, 'end_at', e.end_at,
        'all_day', e.all_day, 'location', e.location, 'description', e.description,
        'rrule', e.rrule, 'exdates', e.exdates, 'ics_uid', e.ics_uid))
      from public.events e where e.calendar_id = c.id), '[]'::jsonb))
  from public.calendars c
  where token is not null and c.public_token = token;
$$;

revoke all on function public.set_calendar_public(uuid, boolean), public.public_calendar(uuid) from public, anon, authenticated;
grant execute on function public.set_calendar_public(uuid, boolean) to authenticated;
grant execute on function public.public_calendar(uuid) to anon, authenticated;

-- Local AI: the website queues a request in ai_requests; a worker on the
-- owner's computer (worker/agenda-ai-worker.mjs, service role) answers it with
-- a local AI and keeps a heartbeat with its backends in ai_workers.
create table if not exists public.ai_workers (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  backends text[] not null default '{}',
  seen_at timestamptz not null default now()
);

create table if not exists public.ai_requests (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
  backend text not null,
  payload jsonb not null,
  status text not null default 'pending' check (status in ('pending', 'working', 'done', 'error')),
  result jsonb,
  error text,
  created_at timestamptz not null default now()
);

alter table public.ai_workers enable row level security;
alter table public.ai_requests enable row level security;
drop policy if exists ai_workers_read on public.ai_workers;
create policy ai_workers_read on public.ai_workers for select to authenticated using (user_id = auth.uid());
drop policy if exists ai_requests_read on public.ai_requests;
create policy ai_requests_read on public.ai_requests for select to authenticated using (user_id = auth.uid());
drop policy if exists ai_requests_insert on public.ai_requests;
create policy ai_requests_insert on public.ai_requests for insert to authenticated with check (user_id = auth.uid() and status = 'pending');
drop policy if exists ai_requests_delete on public.ai_requests;
create policy ai_requests_delete on public.ai_requests for delete to authenticated using (user_id = auth.uid());

revoke all on public.ai_workers, public.ai_requests from public, anon, authenticated;
grant select on public.ai_workers, public.ai_requests to authenticated;
grant insert (backend, payload) on public.ai_requests to authenticated;
grant delete on public.ai_requests to authenticated;

do $$
declare
  table_name text;
begin
  if not exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    create publication supabase_realtime;
  end if;
  foreach table_name in array array['profiles', 'calendars', 'calendar_members', 'events', 'event_guests'] loop
    if not exists (
      select 1 from pg_publication_tables
      where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = table_name
    ) then
      execute format('alter publication supabase_realtime add table public.%I', table_name);
    end if;
  end loop;
end;
$$;

commit;
