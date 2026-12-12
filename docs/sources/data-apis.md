# Data API cards (M0.2a)
Probed live 2026-12-12 from this machine with curl. Terms read from each provider's own pages.

## API-1 OpenStreetMap Overpass: probe FAILED, no count obtained
command: curl -s -m 90 -w "HTTP %{http_code}\n" --data-urlencode 'data=[out:json][timeout:60];area["name"="San Francisco"]["boundary"="administrative"]["admin_level"="8"]->.a;(node["amenity"~"^(restaurant|fast_food|cafe)$"]["cuisine"](area.a););out count;' https://overpass-api.de/api/interpreter
status: HTTP 200 (error body)
excerpt:
  {"error": "Your queries are permanently banned from overpass-api.de. Please install your own Overpass API or use a commercial service.
  Do not contact administrators or Fossgis about this ban! We have no bandwidth to spare."}
alternatives tried (same query, listed on the OSM wiki):
  https://overpass.kumi.systems/api/interpreter -> HTTP 200, body "Error: runtime error: open64: 2 No such file or directory /opt/osm/db//osm3s_osm_base Unix_Socket::7"
  https://overpass.private.coffee/api/interpreter -> HTTP 200, same runtime error body
  https://maps.vk.com/osm/tools/overpass/api/interpreter -> HTTP 504 Gateway Time-out
result: restaurant count for SF = UNVERIFIED (no instance answered). The lead must pick another source (own Overpass, commercial tier, or a Geofabrik extract) or retry later from another IP. Note: area["name"="San Francisco"] with admin_level 8 is our guess at the area selector: unverified.
card: terms
claim: Main instance forbids commercial use; other instances state own limits (Overpass.ch free 10k req/month, 30 req/min).
url: https://wiki.openstreetmap.org/wiki/Overpass_API
version: wiki page (no version)
fetched: 2026-12-12
quote: "Usage in commercial apps and websites is against the usage policy in pretty much all cases."
card: licence
claim: OSM data is ODbL; credit OpenStreetMap and its contributors.
url: https://www.openstreetmap.org/copyright
version: n/a
fetched: 2026-12-12
quote: "as long as you credit OpenStreetMap and its contributors" (fetch-tool paraphrase of the page, exact wording unverified)

## API-2 DataSF Analysis Neighborhoods
command: curl -s -L -G 'https://data.sf.gov/resource/j2bu-swwd.geojson' --data-urlencode '$select=nhood' --data-urlencode '$limit=3'
note: old host data.sfgov.org returns HTTP 301 to data.sf.gov (the site banner says the address changed).
status: HTTP 200
excerpt:
  { "type": "FeatureCollection", "features": [{"type":"Feature","geometry":null,"properties":{"nhood":"Bayview Hunters Point"}},
  {"type":"Feature","geometry":null,"properties":{"nhood":"Bernal Heights"}},
  {"type":"Feature","geometry":null,"properties":{"nhood":"Castro/Upper Market"}}], ... }
count command: curl -s 'https://data.sf.gov/resource/j2bu-swwd.json?$select=count(*)'  -> HTTP 200, [{"count":"41"}]
polygons: curl -s 'https://data.sf.gov/resource/j2bu-swwd.geojson?$limit=1' -> HTTP 200, geometry.type MultiPolygon, property nhood (geometry is null when $select omits the geometry column).
licence: curl -s https://data.sf.gov/api/views/j2bu-swwd.json -> license name "Open Data Commons Public Domain Dedication and License", id PDDL, termsLink http://opendatacommons.org/licenses/pddl/1.0/ (first-party dataset metadata; the dataset web page itself returned no licence text to the fetch tool).
url: https://data.sf.gov/resource/j2bu-swwd.geojson
version: dataset j2bu-swwd, live API
fetched: 2026-12-12
quote: "Open Data Commons Public Domain Dedication and License" (API metadata field license.name)
rate limit: not read from DataSF pages: unverified.

## API-3 TheMealDB
commands (test key 1):
  curl -s -w "\nHTTP %{http_code}\n" 'https://www.themealdb.com/api/json/v1/1/list.php?c=list'
  curl -s -w "\nHTTP %{http_code}\n" 'https://www.themealdb.com/api/json/v1/1/list.php?a=list'
  curl -s -w "\nHTTP %{http_code}\n" 'https://www.themealdb.com/api/json/v1/1/filter.php?a=Italian'
status: all HTTP 200. Counts: 14 categories, 195 areas, 21 Italian meals.
excerpts:
  list.php?c=list : {"meals":[{"strCategory":"Beef"},{"strCategory":"Breakfast"},{"strCategory":"Chicken"},...
  list.php?a=list : {"meals":[{"strArea":"Afghan","strCountry":"Afghanistan"},{"strArea":"Albanian","strCountry":"Albania"},{"strArea":"Algerian","strCountry":"Algeria"},...
  filter.php?a=Italian : {"meals":[{"strMeal":"Budino Di Ricotta","strMealThumb":"https:\/\/www.themealdb.com\/images\/media\/meals\/1549542877.jpg","idMeal":"52961","strArea":"Italian","strCountry":"Italy"},...
url: https://www.themealdb.com/api.php
version: n/a
fetched: 2026-12-12
quote: "However you must become a supporter if releasing publicly on an appstore."
terms: https://www.themealdb.com/terms_of_use.php quote: "You may use our API to develop apps and services as long as you stay within the rate limit." (limit number not stated) and "must mention us as the source of the data" (attribution). Test key "1" is for development or educational use.
note: the area list is a global list of 195 areas (shape differs from the wider area names a delivery app would use); area names are cuisines but also include odd values: check before use.

## API-4 Open-Meteo
forecast command: curl -s -w "\nHTTP %{http_code}\n" 'https://api.open-meteo.com/v1/forecast?latitude=37.7749&longitude=-122.4194&hourly=temperature_2m,precipitation,weather_code&forecast_days=1'
status: HTTP 200, 24 hourly rows, timezone GMT by default.
excerpt:
  "hourly_units":{"time":"iso8601","temperature_2m":"°C","precipitation":"mm","weather_code":"wmo code"}
  "time":["2026-12-12T00:00","2026-12-12T01:00","2026-12-12T02:00",...]  "temperature_2m":[12.5,10.8,9.2,...]
  "precipitation":[0.0,0.0,0.0,...]  "weather_code":[0,0,0,...]
archive command: curl -s -w "\nHTTP %{http_code}\n" 'https://archive-api.open-meteo.com/v1/archive?latitude=37.7749&longitude=-122.4194&start_date=2026-11-10&end_date=2026-11-11&hourly=temperature_2m,precipitation,weather_code&timezone=America%2FLos_Angeles'
status: HTTP 200, 48 hourly rows.
excerpt:
  "timezone":"America/Los_Angeles","utc_offset_seconds":-28800
  "time":["2026-11-10T00:00","2026-11-10T01:00","2026-11-10T02:00",...]  "temperature_2m":[14.9,14.2,13.6,...]
  "precipitation":[0.0,0.0,0.0,...]  "weather_code":[0,0,0,...]
note: response snaps coordinates to grid (forecast latitude 37.763283 longitude -122.41286).
card forecast endpoint: url https://open-meteo.com/en/docs ; fetched 2026-12-12 ; version n/a ; quote (fetch-tool summary, verbatim unverified): "Integer (0-92)." for past_days; forecast_days up to 16, default 7.
card archive: url https://open-meteo.com/en/docs/historical-weather-api ; fetched 2026-12-12 ; quote: "Daily with 5 days delay." (ERA5 update cadence). So "past 30 days" ends about 5 days before today for ERA5; use forecast endpoint past_days for the latest days.
card terms: url https://open-meteo.com/en/terms ; fetched 2026-12-12 ; quote: "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute." Free API is non-commercial only; commercial use needs a subscription (summary by fetch tool; exact wording unverified). Licence CC BY 4.0 with attribution: stated on the same page.
