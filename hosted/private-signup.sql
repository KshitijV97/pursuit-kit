-- Run once as the project administrator on an empty, dedicated project.
-- Substitute a lowercase SHA-256 hex digest of the normalized invited email.
-- The runtime role has read access only to the new account ID.
begin;
create table pursuit_private.pk_registration (
    slot integer primary key check (slot = 1),
    owner_id text not null unique
);
alter table pursuit_private.pk_registration enable row level security;
create policy read_registration on pursuit_private.pk_registration for select to pursuit_render using (true);
revoke all on pursuit_private.pk_registration from public, anon, authenticated;
grant select on pursuit_private.pk_registration to pursuit_render;
create function pursuit_private.register_owner()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
    if new.email is null or encode(sha256(convert_to(lower(trim(new.email)), 'UTF8')), 'hex')
            <> 'OWNER_EMAIL_SHA256' then
        raise exception 'Registration is private';
    end if;
    insert into pursuit_private.pk_registration(slot, owner_id) values (1, new.id::text);
    return new;
end;
$$;
revoke all on function pursuit_private.register_owner() from public, anon, authenticated;
create trigger pursuit_private_signup after insert on auth.users
    for each row execute function pursuit_private.register_owner();
commit;
