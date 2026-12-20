-- Chronicle 1.0: enforce friendship request invariants at the database boundary.
-- The pair_low/pair_high columns are generated columns and already enforce one row per pair.

create or replace function private.chronicle_prepare_friendship()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.requester_id is distinct from (select auth.uid()) then
    raise exception 'Friend request must be created by the signed-in user' using errcode = '42501';
  end if;

  if new.status is distinct from 'pending' then
    raise exception 'New friend requests must start as pending' using errcode = '23514';
  end if;

  if new.requester_id = new.addressee_id then
    raise exception 'You cannot add yourself' using errcode = '23514';
  end if;

  if exists (
    select 1
    from public.chronicle_blocks b
    where (b.blocker_id = new.requester_id and b.blocked_id = new.addressee_id)
       or (b.blocker_id = new.addressee_id and b.blocked_id = new.requester_id)
  ) then
    raise exception 'Friend request is not allowed because one user has blocked the other' using errcode = '42501';
  end if;

  return new;
end;
$$;

revoke all on function private.chronicle_prepare_friendship() from public, anon, authenticated;

drop trigger if exists chronicle_friendships_prepare_insert on public.chronicle_friendships;
create trigger chronicle_friendships_prepare_insert
before insert on public.chronicle_friendships
for each row execute function private.chronicle_prepare_friendship();
