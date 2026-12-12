do $$
declare
  r record;
begin
  for r in
    select * from (values
      ('loader', 'wh.loader_pw', 'login inherit'),
      ('semlayer_runner', 'wh.runner_pw', 'login noinherit'),
      ('ontology_reader', 'wh.ontology_pw', 'login inherit'),
      ('sim_reader', 'wh.sim_pw', 'login inherit')
    ) as v (name, setting, attrs)
  loop
    if not exists (select 1 from pg_roles where rolname = r.name) then
      execute format('create role %I', r.name);
    end if;
    execute format('alter role %I %s password %L', r.name, r.attrs, current_setting(r.setting));
  end loop;

  for r in
    select name from unnest(array['admin', 'analyst', 'analyst_northeast', 'analyst_northwest',
      'analyst_southeast', 'analyst_southwest']) as n (name)
  loop
    if not exists (select 1 from pg_roles where rolname = r.name) then
      execute format('create role %I nologin', r.name);
    end if;
  end loop;
end
$$;

grant analyst to analyst_northeast, analyst_northwest, analyst_southeast, analyst_southwest;
grant admin, analyst_northeast, analyst_northwest, analyst_southeast, analyst_southwest
  to semlayer_runner with inherit false, set true;

create schema staging authorization loader;
create schema core authorization loader;
create schema ops authorization loader;
