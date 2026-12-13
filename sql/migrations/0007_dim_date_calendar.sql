insert into core.dim_date (date_key, day_of_week, day_name, is_weekend, week_start, month_start, year)
select
  d::date,
  extract(isodow from d)::smallint,
  to_char(d, 'FMDay'),
  extract(isodow from d) >= 6,
  date_trunc('week', d)::date,
  date_trunc('month', d)::date,
  extract(year from d)::smallint
from generate_series(date '2025-01-01', date '2030-12-31', interval '1 day') as d
on conflict (date_key) do nothing;
