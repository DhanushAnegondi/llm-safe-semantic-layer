set local role loader;

grant usage on schema core to admin, analyst, ontology_reader, sim_reader;
grant select on all tables in schema core to admin, analyst, ontology_reader;
grant select on core.dim_zone, core.dim_restaurant, core.dim_menu_item, core.dim_customer, core.dim_courier,
  core.fct_weather_hourly to sim_reader;
alter default privileges for role loader in schema core grant select on tables to admin, analyst, ontology_reader;

grant usage on schema ops to semlayer_runner, analyst;
grant insert on ops.query_audit to semlayer_runner;
grant select on ops.dimension_values, ops.analyst_region, ops.batch_log to semlayer_runner;
grant select on ops.analyst_region to analyst;

alter table core.fct_orders enable row level security;
alter table core.fct_order_items enable row level security;
alter table core.fct_refunds enable row level security;

create policy all_rows on core.fct_orders for select to admin, ontology_reader using (true);
create policy all_rows on core.fct_order_items for select to admin, ontology_reader using (true);
create policy all_rows on core.fct_refunds for select to admin, ontology_reader using (true);

create policy own_region on core.fct_orders for select to analyst
  using (region = (select r.region from ops.analyst_region r where r.role_name = current_user));
create policy own_region on core.fct_order_items for select to analyst
  using (region = (select r.region from ops.analyst_region r where r.role_name = current_user));
create policy own_region on core.fct_refunds for select to analyst
  using (region = (select r.region from ops.analyst_region r where r.role_name = current_user));
