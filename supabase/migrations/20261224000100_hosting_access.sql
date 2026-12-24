-- Only the verified current administrator is seeded. Add employees in Users.
create table public.hn_publishers(
 uid uuid primary key references auth.users(id) on delete cascade,
 granted_at timestamptz default now() not null,
 granted_by uuid, locked boolean not null default false
);
alter table public.hn_publishers enable row level security;
revoke all on public.hn_publishers from public, anon, authenticated;
grant select,insert,delete on public.hn_publishers to service_role;
create function public.hn_is_publisher() returns boolean
language sql stable security definer set search_path='' as $$
 select exists(select from public.hn_publishers h join public.profiles p on p.id=h.uid where h.uid=auth.uid() and p.is_active)
$$;
revoke all on function public.hn_is_publisher() from public,anon;
grant execute on function public.hn_is_publisher() to authenticated;
create function public.hn_guard_new_link() returns trigger
language plpgsql security definer set search_path='' as $$
begin
 if not exists(select from public.hn_publishers h join public.profiles p on p.id=h.uid where h.uid=new.created_by and p.is_active)
 or (auth.uid() is not null and auth.uid()<>new.created_by) then
   raise exception '此账号可导出 HTML 自行托管，未开通本站发布权限' using errcode='42501';
 end if;
 return new;
end $$;
revoke all on function public.hn_guard_new_link() from public,anon,authenticated;
create trigger hn_new_doc before insert on public.document_policy_links for each row execute function public.hn_guard_new_link();
create trigger hn_new_template before insert on public.policy_links for each row execute function public.hn_guard_new_link();
insert into public.hn_publishers(uid,locked)
select p.id,true from public.profiles p join auth.users u on u.id=p.id
where p.role='admin' and p.is_active and u.email_confirmed_at is not null and lower(u.email)=lower(p.email);
do $$begin
 if (select count(*) from public.hn_publishers where locked)<>1 then raise exception 'Verify the single active administrator before enabling';end if;
end$$;