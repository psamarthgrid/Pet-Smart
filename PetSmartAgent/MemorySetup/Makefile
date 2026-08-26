ifneq (,$(wildcard .env))
include .env
export
endif

POSTGRES_USER ?= petfamily
POSTGRES_DB ?= pet_family_memory

.PHONY: up down reset logs psql status migrate

up:
	docker compose up -d

down:
	docker compose down

# Drops the data volume so the sql/ init scripts (001-012, frozen — see
# alembic/versions/a57cea59468a_baseline_001_through_012.py) re-run from
# scratch on next `up`. A fresh volume is NOT at the current schema until
# `make migrate` also runs — 013 onward exists only as Alembic revisions.
reset:
	docker compose down -v
	docker compose up -d
	@echo "Waiting for Postgres to accept connections before migrating..."
	@until docker compose exec -T postgres pg_isready -U $(POSTGRES_USER) -d $(POSTGRES_DB) >/dev/null 2>&1; do sleep 1; done
	$(MAKE) migrate

logs:
	docker compose logs -f postgres

psql:
	docker compose exec postgres psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

status:
	docker compose ps

# Applies every schema change past the 001-012 baseline (013 onward) to
# whichever database PG*/POSTGRES_* env vars point at — the existing dev DB,
# or a freshly reset one. Idempotent: alembic upgrade head is a no-op if
# already current. See MemorySetup/alembic/README.md and the baseline
# revision's docstring for why 001-012 are never touched by this.
migrate:
	.venv/bin/alembic upgrade head
