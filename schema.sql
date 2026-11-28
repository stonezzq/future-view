create table if not exists public.topics (id text primary key, title text not null, category text not null, theme text not null unique, rules text not null, deadline timestamptz not null, published boolean default false, result text check(result in ('yes','no','void')));
create table if not exists public.snapshots (topic_id text references topics, day date not null, probability numeric check(probability between 0 and 1), primary key(topic_id,day));
create table if not exists public.votes (topic_id text references topics, user_id uuid references auth.users on delete cascade, choice text check(choice in ('yes','no','unsure')), created_at timestamptz default now(), primary key(topic_id,user_id));
alter table topics enable row level security; alter table snapshots enable row level security; alter table votes enable row level security;
create policy topic_read on topics for select to anon,authenticated using(published);
create policy own_votes on votes for select to authenticated using(user_id=auth.uid());
create policy vote_insert on votes for insert to authenticated with check(user_id=auth.uid() and exists(select 1 from topics t where t.id=topic_id and t.published and t.result is null and t.deadline>now()));
create or replace function public.reveal(p_id text) returns jsonb language plpgsql security definer set search_path=public as $$ declare r jsonb; begin
if not exists(select 1 from votes where topic_id=p_id and user_id=auth.uid()) then raise exception 'Vote first'; end if;
select jsonb_build_object('yes',count(*) filter(where choice='yes'),'no',count(*) filter(where choice='no'),'unsure',count(*) filter(where choice='unsure'),'history',coalesce((select jsonb_agg(jsonb_build_object('day',day,'probability',probability) order by day) from snapshots where topic_id=p_id),'[]'::jsonb)) into r from votes where topic_id=p_id; return r; end $$;
revoke all on function public.reveal(text) from public; grant execute on function public.reveal(text) to authenticated;
