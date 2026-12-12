# Decisions

| id | date | decision | why | reverses if |
|---|---|---|---|---|
| D-001 | 2026-12-12 | Restaurants from OpenStreetMap through the maps.mail.ru Overpass mirror; ~300 sampled deterministically, stratified by cuisine | overpass-api.de bans this IP (M0.2a); the mirror returned 2,983 SF nodes, 2,321 with a cuisine tag (lead probe 18:14 UTC) | the mirror fails twice: BBBike SanFrancisco.osm.pbf extract (33 MB, 200 OK) |
| D-002 | 2026-12-12 | Auto Ontology runs its own pgvector Postgres; the warehouse is a separate Postgres 17 it reads as a source | compose forces POSTGRES_HOST to its own service (auto-ontology.md C-6) | a documented external-DB setting appears |
| D-003 | 2026-12-12 | Auto Ontology model roles use the NVIDIA API (Nemotron); Claude is only the spec selector | the client is ChatNVIDIA unless the model id is OpenAI-family; embed and rerank need NIM-style endpoints (llm_invoke.py, rerank.py @7070611) | - |
| D-004 | 2026-12-12 | Fact tables hold more than the ~300-row seed rule (orders ~tens of thousands); dims stay near it | the user asked for a full, close-to-real food delivery dataset; metrics over 30 days need volume | memory or run time hurts the 15 GB laptop |
