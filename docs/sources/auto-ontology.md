# Source card: NVIDIA Auto Ontology

Source of record: `vendor/auto-ontology` (git-ignored clone of https://github.com/NVIDIA/auto-ontology) at commit `7070611` ("Add an Oracle Database connector (#650)").
Converter: https://github.com/apache/ossie-converters, `nvidia/` at commit `ba8c7b8` (the commit Auto Ontology pins in `vendor/auto-ontology/pyproject.toml:39`).
Fetched/read: 2026-12-12. Paths below are relative to `vendor/auto-ontology/` unless they start with `ossie-converters:`.
Format per claim: claim / source / quote (verbatim, under 40 words). C-n ids are for the M0.3 design to cite.

## A. Services, images, ports

C-1. Compose defines six long-lived or one-shot services: `postgres`, `pgadmin`, `auto-ontology` (backend), `ingestion-service`, `auto-ontology-migrate` (one-shot), `frontend-migrate` (one-shot), `auto-ontology-frontend`.
source: `docker-compose.yml` (service keys)
quote: "image: pgvector/pgvector:pg17" (postgres); "image: dpage/pgadmin4:latest" (pgadmin)

C-2. Backend, ingestion and migrate share one locally built image `auto-ontology:latest`; the frontend and its migrate job share `auto-ontology-frontend:latest`. Both are built from the repo (`docker compose up -d --build`), not pulled.
source: `docker-compose.yml`; `skills/nvidia-ontology-setup/SKILL.md` ("Local: Docker Compose")
quote: "This builds `auto-ontology` and `auto-ontology-frontend`, starts Postgres, pgAdmin, and the ingestion service, runs two one-shot migrate jobs, and starts the app"

C-3. Host ports: Postgres `${POSTGRES_PORT}:5432`, pgAdmin 5050, backend FastAPI 3001, ingestion 3002, frontend 3000. MCP server is 3003 but is NOT a compose service (run separately).
source: `docker-compose.yml` (ports); `README.md` component table
quote: "Browser and API clients go through the web app on port 3000, and MCP clients through the MCP server on port 3003"

C-4. 3001 and 3002 must stay private: FastAPI trusts a forwarded user header and the ingestion endpoints have no authentication.
source: `README.md` ("Configuration" section)
quote: "the ingestion service's endpoints (ingest, delete, reset, compile) have no authentication of their own."

C-5. Memory/CPU sizing: the compose file sets no `mem_limit`/`deploy.resources`, and README/DEPLOYMENT.md state no RAM figure (grep for GB/memory/resources found only the KumoRFM note). unverified: minimum memory for the stack.
source: `docker-compose.yml`, `README.md`, `DEPLOYMENT.md` (checked, nothing found)

## B. Postgres and environment

C-6. Auto Ontology runs its OWN Postgres with pgvector (PostgreSQL 17); the app stores catalog, ontology, embeddings and app data there. The warehouse is a separate source reached by connection string. Compose forces `POSTGRES_HOST: postgres` on every app container, so the shipped compose does not point at an external Postgres. Running against an external pgvector Postgres is unverified (the dev flow uses `POSTGRES_HOST=localhost` from `.env.example`, but no doc says an external server is supported). Recommendation for design: keep its own `pgvector/pgvector:pg17` container on a different host port than our warehouse Postgres.
source: `README.md` component table; `docker-compose.yml` environment blocks
quote: "Postgres + pgvector | PostgreSQL 17 | Catalog, ontology, app data, vector store | 5432"

C-7. Required env for Compose (all four must be set, else every page fails with a Better Auth default-secret error): `AUTH_SECRET`, `APP_URL`, `AUTO_ONTOLOGY_ADMIN_EMAIL`, `AUTO_ONTOLOGY_ADMIN_PASSWORD`. Also needed for chat/ingest: a model key. Postgres vars (`POSTGRES_USER/PASSWORD/DATABASE/PORT`) and `PGADMIN_EMAIL/PASSWORD` are interpolated by compose, so they must exist in `.env` too.
source: `skills/nvidia-ontology-setup/SKILL.md` ("Local: Docker Compose"); `.env.example`; `docker-compose.yml`
quote: "`AUTH_SECRET` and `APP_URL` are required. Without them every page fails with a Better Auth \"default secret\" error."

C-8. Model roles: four (`REASONING`, `NON_REASONING`, `EMBED`, `RERANK`), each with `<ROLE>_ENDPOINT/_API_KEY/_MODEL`; fields fall back to `DEFAULT_MODELS_*`, and `*_API_KEY` falls back to the legacy `NVIDIA_API_KEY`. NVIDIA API defaults are fine with an `nvapi-` key: reasoning and non-reasoning `nvidia/nemotron-3.5-lightning-30b-a3b`, embed `nvidia/nemotron-3.5-embed-1b`, rerank `nvidia/nemotron-3.5-rerank-8b` (rerank endpoint is on `ai.api.nvidia.com`, not `integrate`). Ingest and query must use the same embedding model.
source: `README.md` ("model roles" table); `.env.example`
quote: "`*_API_KEY` also falls back to the legacy `NVIDIA_API_KEY`."
note: `.env.example` sets `EMBED_*` and `RERANK_*` explicitly with the comment "Set explicitly: unset fields would fall back to the DEFAULT_MODELS_ chat model above." Copy those lines or set the embed endpoint/model, otherwise embeddings would call the chat model.

C-9. Feature flags relevant to us: `semantic_compilation_enabled` defaults to false; `table_sql_attributes_enabled` (derived-metric SQL attributes, one LLM call per term with at least two columns) default off; `semantic_fk_validation_enabled` default on (it runs `SELECT DISTINCT ... LIMIT 20` and `JOIN ... LIMIT 1` against the warehouse to check inferred FKs).
source: `frontend/lib/featureFlags.generated.ts` (`semantic_compilation_enabled: false`); `.env.example` comments for the other two
quote: "Controlled by the semantic_fk_validation_enabled feature flag (on by default; Settings row first, then this env var)."

## C. Registering the Postgres source

C-10. Two ways, only one is used: UI-managed connections (also via REST) take priority; `CONNECTION_STRINGS` (comma- or newline-separated URLs, scheme `postgresql://` or `postgres://`) is the fallback and cannot carry schema/table filters. Caveat: docs/connections.md says ingestion prefers `CONNECTION_STRINGS` when set while answering prefers UI-managed ones; use exactly one per deployment.
source: `docs/connections.md`
quote: "Use one per deployment, because the two code paths order them differently"

C-11. Schema scoping needs a UI-managed connection (REST): a `schemas` allowlist plus `table_allow_regex`/`table_deny_regex` (deny wins, names unqualified, case-sensitive). `CONNECTION_STRINGS` has neither. Table-level exclusion is not guaranteed end-to-end (issue #255): skills say tables that "must never be catalogued, sampled, or embedded" cannot be promised.
source: `docs/connections.md` ("Connections added in the UI"); `connectors/registry.py:129` (`schema_filter` reads `connection["schemas"]`); `skills/nvidia-ontology-setup/SKILL.md` ("Connect a source")
quote: "Each connection can be scoped with a schema allowlist plus `table_allow_regex` / `table_deny_regex`, applied at catalog extraction. Deny wins"

C-12. REST connection body for Postgres: `POST /api/connections/test` then `POST /api/connections`, body `{"connection": {...}}` with required keys `type` ("postgresql"|"postgres"), `host`, `user`, `password`, `database`, optional `port` (default 5432), plus optional `schemas` (list), `table_allow_regex`, `table_deny_regex`. Test returns `{success, schemas[]}`. Admin only (`connection:manage`). 201 only means saved; ingest is triggered best-effort.
source: `docs/openapi/auto-ontology-api.json` (`ConnectionBody`: required `connection`; `ConnectionTestResponse`); `auto_ontology/connectors/connection_string_factory.py:100-108`; `skills/nvidia-ontology-setup/SKILL.md`
quote: "The 201 only means it was saved: ingestion is triggered best-effort and may fail or still be running."
note: the exact OpenAPI schema of `connection` is `additionalProperties: true`; the key list above comes from the connector source, not a published schema.

C-13. Read-only: the agent sends only SELECT/WITH queries, but the docs say only the DB account's grants enforce read-only. Use a SELECT-only role (stated for Oracle; same principle). For our warehouse: unverified that Postgres connector enforces a read-only transaction.
source: `docs/connections.md` ("Oracle")
quote: "Connect with an account that has only `SELECT` grants. The agent sends only `SELECT` and `WITH` queries"

C-14. Source database name is the lookup key and must be unique per connection (create returns an error "A connection for database ... already exists").
source: `auto_ontology/server/connections/service.py:190-197`

## D. Authentication without the UI

C-15. Self-service sign-up is off; the bootstrap admin comes from `AUTO_ONTOLOGY_ADMIN_EMAIL/PASSWORD`. Scripts use an API token sent as `x-api-key` (or `Authorization: Bearer`). A token acts as its owner; every authenticated route accepts it.
source: `docs/authentication.md`
quote: "Send it as `x-api-key` (or `Authorization: Bearer <token>`) on any `/api/...` call"

C-16. Minting a token requires a signed-in session: UI menu -> API Tokens -> New token (shown once). Tokens cannot create tokens. The docs do not describe a REST call for the first token mint or for an admin login. Better Auth routes exist under `/api/auth/*`, but their use for a headless sign-in is unverified. Design implication: one manual step (admin signs in once and mints a token into `.env`).
source: `docs/authentication.md`
quote: "Tokens cannot manage tokens. Creating and revoking tokens requires a signed-in session"

C-17. Call the web app (port 3000), not FastAPI 3001, for every `/api` call.
source: `docs/conversation-api.md` ("Trust boundary"); `skills/nvidia-ontology-management/references/write-api.md`
quote: "Call the Next.js gateway (`APP_URL`, port 3000 in Docker Compose)."

## E. Trigger and await ingest + compile

C-18. Compile is off by default. Turn it on with `PUT /api/configurations/semantic-compilation` body `{"enabled": true}` (admin, `semanticCompilation:manage`) or `PUT /api/configurations/feature-flags` body `{"key":"semantic_compilation_enabled","enabled":true}`. Enabling immediately starts a run and the scheduler; the trigger is best-effort (setting persists if the ingestion service is down).
source: `docs/openapi/auto-ontology-api.json` (`/api/configurations/semantic-compilation` PUT); `skills/nvidia-ontology-management/references/write-api.md` ("Compilation", "Feature flags")
quote: "Enabling also kicks off a compilation run immediately and starts the ingestion service's scheduler"

C-19. Ingest is triggered by creating the connection, by the scheduler (runs at start then every `INGEST_INTERVAL_HOURS`, default 24), or directly on the unauthenticated ingestion service: `POST :3002/ingest` (body = connection dict, 202), `POST :3002/semantic/compile` (202), `GET :3002/semantic/status`, `POST :3002/semantic/stop`, `POST :3002/semantic/reset`. These are internal; a design that uses them must keep 3002 private (compose publishes it on the host, so bind or firewall).
source: `auto_ontology/ingestion_service/router.py:74,81,91,113,131,149`; `.env.example` (`INGEST_INTERVAL_HOURS`)
quote: "The ingestion service runs one ingest at startup, then every INGEST_INTERVAL_HOURS thereafter."
note: request bodies of `/semantic/compile` not read; unverified.

C-20. Readiness (REST, authenticated via `x-api-key`, permission `chat:use`): `GET /api/semantic-compilation/status` returns `{calculated, running, last_success_at, last_failure_at}`. `calculated` only means at least one Term exists; `running:false` does not prove the ingestion service is reachable. Wait loop: poll until `running == false` and `calculated == true` and `last_failure_at` is not newer than `last_success_at`.
source: `docs/openapi/auto-ontology-api.json` (`SemanticStatusResponse`); `skills/nvidia-ontology-management/references/write-api.md`
quote: "`calculated` only means at least one Term exists; `running: false` does not prove the ingestion service is reachable."
note: the success-condition expression in the wait loop is our inference from the field names, not a documented rule.

C-21. Other readiness probes: `GET /api/health` (unauthenticated, 200 `{status:ok}` or 503 `degraded`, probes Postgres); `GET /api/datasources/dbs` lists ingested databases and tables; MCP `check_readiness` reports both a compiled layer and a live connection (`can_execute_sql`) and "every blocker at once".
source: `docs/openapi/auto-ontology-api.json`; `docs/mcp.md` ("About `check_readiness`")
quote: "`databases` can be non-empty while `can_execute_sql` is false: the catalog outlives the connection it was ingested from"

C-22. Compile duration and cost (LLM calls per term, runtime for a ~300-row-per-table seed schema): unverified, not documented.

## F. Export and the Ossie YAML

C-23. Exact call: `POST /api/model/export` on :3000, header `x-api-key`, JSON body `ExportRequest = {"databases": [<catalog database IDs>], "format": "auto_ontology"|"ossie", "include_ontology": false}`. Empty `databases` = all. Admin permission `modelInterchange:export`. Response `application/x-yaml` (a string); with `include_ontology: true` (Ossie only) it is `application/zip` containing `semantic_model.yaml`, `ontology.yaml`, `mapping.yaml`. The `databases` values are catalog database IDs (get them from `GET /api/datasources/dbs`), not names.
source: `docs/openapi/auto-ontology-api.json` (`ExportRequest`, `/api/model/export`); `auto_ontology/server/model_interchange/service.py:48,252-276`
quote: "Apache Ossie only: also export the terms as an Ossie ontology, with a mapping onto the semantic model, as a zip of the three documents."
note: the `ExportRequest` and `format` enum come from the schema; the ID-vs-name statement from `write-api.md` ("catalog database **IDs**"). The exact JSON shape of an item in `GET /api/datasources/dbs` was not read: unverified.

C-24. Ossie YAML top-level: `version` (fixture `0.3.0.dev0`), `name`, `description`, `ai_context`, `datasets[]`, `relationships[]`, `metrics[]`. Import accepts Ossie by detecting `version`, `name`, `datasets` at the root; legacy `semantic_model` wrapper is rejected.
source: `ossie-converters:nvidia/tests/fixtures/sales.ossie.yaml`; `skills/nvidia-ontology-management/SKILL.md` ("Bulk import / export"); `ossie-converters:nvidia/README.md`
quote: "Ossie documents hold one model at the root; legacy `semantic_model` wrappers are rejected."

C-25. Dataset = one table per term. Fields: `name`, `source` (`database.schema.table`, fixture `analytics.public.orders`), `primary_key[]`, `description`, `ai_context.synonyms`, `fields[]`. Each field has `name`, `expression.nonportable_dialects[] = {dialect, expression}` (dialect `ANSI_SQL`) and `dimension.is_time` (bool). A plain column maps to the column name expression; a computed field (an Auto Ontology manual SQL attribute) carries the SQL expression (fixture `subtotal - discount`).
source: `ossie-converters:nvidia/tests/fixtures/sales.ossie.yaml` lines 20-75; `ossie-converters:nvidia/README.md` ("Mapping")
quote: "Field backed by one column | Term column attribute"; "Computed field | SQL attribute"
note: field `datatype` is documented in the mapping table ("Field `datatype` | Physical type of that column") but is absent from the fixture because the source columns had empty types.

C-26. Relationships carry join columns and a direction, cardinality only sometimes: fixture shape `{name, from, to, from_columns[], to_columns[]}`. The exporter always writes them from the many (referencing) side to the key side, which Ossie reads as default `ManyToOne`; it writes `cardinality: OneToOne` only when both column sets are a primary/unique key of their datasets. Source cardinality values accepted: `ManyToOne`, `OneToOne`, `OneToMany` (OneToMany sides are swapped). So a measure-fan-out guard cannot rely on the export for 1:N vs N:N; it must be verified against data.
source: `ossie-converters:nvidia/src/ossie_nvidia_auto_ontology/native_converter.py:120,2061-2118`; `ossie-converters:nvidia/tests/fixtures/sales.ossie.yaml`
quote: "Each exported relationship leads from referencing columns to a key, which Ossie reads as ``ManyToOne`` while it states no cardinality."
quote2: "Relationship | Joins and foreign keys, from the many side"

C-27. Metrics: Ossie `metrics[]` = Auto Ontology "custom analyses" (full SQL queries). Each has `name`, `description`, `expression.nonportable_dialects[]` (fixture: `ANSI_SQL` plus an extra `SNOWFLAKE` dialect). Metric names must be unique (Ossie metric namespace is global); duplicate custom-analysis names make export fail.
source: `ossie-converters:nvidia/README.md` ("Mapping"); `auto_ontology/server/model_interchange/service.py:219-231`
quote: "Metric | Custom analysis"
note: nothing in the metric block records a grain, aggregation type or unit; the expression is SQL text only.

C-28. Certification: terms and column attributes have `name_certified`/`description_certified` flags in the app (PATCH `/api/terms/{id}`), and import protects certified fields from overwrite. The Ossie export does not carry them: converter source has no `certified` handling and the README lists dropped fields. Also dropped on Ossie export: `ai_context`, dimensions, synonyms (documented as having no Auto Ontology equivalent on import); unverified whether the NATIVE (`format: auto_ontology`) export writes the flags.
source: `skills/nvidia-ontology-management/references/write-api.md` ("Terms"); `auto_ontology/dal/model_interchange.py:853-857,1955-1956`; `ossie-converters:nvidia/README.md` ("Limitations"); grep of `ossie-converters:nvidia/src` returned no match for "certif"
quote: "A certified field keeps its stored value and is reported in *conflicts*, so a document cannot silently overwrite a person's certification."

C-29. Native export structure (`format: auto_ontology`, richer than Ossie): `data_layer.databases[].schemas[].tables[].columns[]` (id, name, description, type, sample_values, is_nullable, is_unique), `data_layer.foreign_keys[]` (`source_column_id`, `target_column_id`), `data_layer.joins[]` (`source_table_id`, `target_table_id`, `join_columns[{source,target}]`), `semantic_layer.terms[]` (`represents`, `columns_attributes[]`, `semantic_fks[]`, `sql_attributes{manual,table,sql,bridge_table}[]`, `custom_analyses[]`), `zones`. IDs are deterministic UUIDs in the fixture. Native joins carry no cardinality either.
source: `ossie-converters:nvidia/tests/fixtures/sales.auto_ontology.yaml`
quote: "foreign_keys: - source_column_id: ... target_column_id: ..." (fixture lines 80-90)

C-30. Round-trip: the converter runs offline (`uv run ossie-nvidia-auto-ontology export|import`, Python 3.11+). Its README names the direction confusingly: subcommand `export` = Ossie -> Auto Ontology, `import` = Auto Ontology -> Ossie. Auto Ontology import of Ossie embeds the full native document in an `NVIDIA_AUTO_ONTOLOGY` extension.
source: `ossie-converters:nvidia/README.md` ("Usage", "Limitations")
quote: "Import embeds the full native document in an `NVIDIA_AUTO_ONTOLOGY` extension to keep the round trip intact"

C-31. Export on a Postgres source: Ossie dataset needs exactly one table per term; a term over several tables is exported as only one table with a warning.
source: `auto_ontology/server/model_interchange/service.py:166-190`; `ossie-converters:nvidia/README.md`
quote: "Each Auto Ontology term must represent exactly one table."

## G. Asking questions

C-32. `POST /api/chat/completions` body `{"question": str, "conversation_id"?: uuid}` returns an SSE stream: events `step`, `sql` (validated query about to run), `result` (`answer.response` prose, `answer.sql_code`, `answer.sql_response_from_db` rows, `answer.thoughts`), `charts`, `error`; ends with `data: [DONE]`. A run takes tens of seconds; use a long timeout (doc example 900 s). Omit `conversation_id` for stateless; overlapping use of one id returns 409.
source: `docs/conversation-api.md`
quote: "The response is a server-sent event stream. Each event's `data:` line holds one JSON object, and the stream ends with `data: [DONE]`"

C-33. MCP `ask_question` wraps the same call and returns answer, SQL and rows as separate fields, rows capped at 100 with `row_count` and `truncated`; read-only MCP tools `check_answerable` and `check_readiness` exist. MCP server needs `AUTO_ONTOLOGY_API_URL` pointing at the web app and OAuth (no token on the MCP server).
source: `docs/mcp.md` ("About `ask_question`")
quote: "Results are capped at 100 rows, with `row_count` and `truncated` reporting what was withheld."

## H. Not verified / open

- Minimum RAM/CPU for the stack (C-5); compile wall-time and LLM-call count (C-22).
- Whether an external Postgres+pgvector can replace the bundled one in Compose (C-6).
- Headless admin login or token minting over REST (C-16).
- Whether the native export includes certification flags (C-28).
- Shape of items returned by `GET /api/datasources/dbs` (needed to map database name -> ID for the export call) (C-23).
- Docker images are built locally; no pulled NVIDIA image tag is documented for Compose (Helm uses the NGC `nvidia` org: `skills/nvidia-ontology-setup/SKILL.md`, not relevant to Compose).
