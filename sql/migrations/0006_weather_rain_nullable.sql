set local role loader;

alter table core.fct_weather_hourly alter column is_rainy drop not null;
