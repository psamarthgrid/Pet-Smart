ifneq (,$(wildcard .env))
include .env
export
endif

POSTGRES_USER ?= petfamily
POSTGRES_DB ?= pet_family_memory

.PHONY: up down reset logs psql status

up:
	docker compose up -d

down:
	docker compose down

# Drops the data volume so the sql/ init scripts re-run from scratch on next `up`.
reset:
	docker compose down -v
	docker compose up -d

logs:
	docker compose logs -f postgres

psql:
	docker compose exec postgres psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

status:
	docker compose ps
