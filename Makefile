.PHONY: env ao-images up down migrate check

AO_COMMIT := 7070611

env:
	bash docker/env.sh

ao-images:
	[ -d vendor/auto-ontology ] || git clone -q https://github.com/NVIDIA/auto-ontology vendor/auto-ontology
	git -C vendor/auto-ontology checkout -q $(AO_COMMIT)
	docker image inspect auto-ontology:latest auto-ontology-frontend:latest >/dev/null 2>&1 || \
	  (cd vendor/auto-ontology && docker compose --env-file .env.example build auto-ontology auto-ontology-frontend)

up: env ao-images
	mkdir -p data/landing data/staging data/sim data/secrets data/semantic/drafts dags dq semantic
	chmod 777 data/staging
	@docker compose ps -q postgres | grep -q . || for p in 55432 55672 58080 3000; do \
	  ! ss -ltn | grep -q ":$$p " || { echo "host port $$p is taken"; exit 1; }; done
	docker compose up -d --build --wait

down:
	docker compose --profile app down

migrate:
	set -a; . ./.env; set +a; MIGRATE_DSN=$$MIGRATE_DSN_HOST uv run python sql/migrate.py

check:
	uv run ruff check . && uv run pytest tests/unit -q
	if [ -n "$$PG_TEST_DSN" ]; then uv run pytest tests/property -q --ignore=tests/property/test_merge_order_independent.py; \
	else echo "property step NOT RUN: PG_TEST_DSN is unset"; fi
