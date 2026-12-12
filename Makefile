.PHONY: env up down migrate check

env:
	bash docker/env.sh

up: env
	mkdir -p data/landing data/staging data/sim data/secrets dags dq semantic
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
