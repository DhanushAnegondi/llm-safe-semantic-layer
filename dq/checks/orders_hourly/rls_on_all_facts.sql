select 'rls_missing' as rule_id, c.relname::text as key
from pg_class as c
inner join pg_namespace as n on n.oid = c.relnamespace
where n.nspname = 'core'
  and c.relkind in ('r', 'p')
  and left(c.relname, 4) <> 'dim_'
  and exists (
      select 1
      from pg_attribute as a
      where a.attrelid = c.oid and a.attname = 'region' and not a.attisdropped
  )
  and (not c.relrowsecurity or not exists (select 1 from pg_policy as p where p.polrelid = c.oid))
