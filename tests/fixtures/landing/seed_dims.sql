insert into core.dim_zone (zone_id, neighborhood, region) values (17, 'Mission', 'northeast');
insert into core.dim_restaurant (restaurant_id, name, cuisine, zone_id, lat, lon, price_tier, is_active)
values (1001, 'Taqueria', 'mexican', 17, 37.76, -122.42, 1, true);
insert into core.dim_menu_item (menu_item_id, restaurant_id, meal_id, name, category, area, price_cents, is_active)
values ('22222222-2222-5222-8222-222222222221', 1001, 1, 'Burrito', 'main', 'mexican', 1000, true),
       ('22222222-2222-5222-8222-222222222222', 1001, 2, 'Taco', 'main', 'mexican', 500, true);
insert into core.dim_customer (customer_id, home_zone_id, segment, signup_date)
values ('11111111-1111-5111-8111-111111111111', 17, 'new', '2026-01-01');
insert into core.dim_date (date_key, day_of_week, day_name, is_weekend, week_start, month_start, year)
values ('2026-12-12', 6, 'Saturday', true, '2026-12-07', '2026-12-01', 2026)
on conflict (date_key) do nothing;
