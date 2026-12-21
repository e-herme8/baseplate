.PHONY: install dev backend frontend test build up down clean reset-db new-tool psql

install:  ## install backend + frontend deps
	cd apps/backend && uv sync
	npm install

dev:  ## run backend (8000) + frontend (5173) together
	@echo "backend -> http://localhost:8000/docs   frontend -> http://localhost:5173"
	@(cd apps/backend && uv run uvicorn app.main:app --reload --port 8000 &) ; \
	 npm run dev

backend:
	cd apps/backend && uv run uvicorn app.main:app --reload --port 8000

frontend:
	npm run dev

test:  ## backend test suite (9 tests, no infra required)
	cd apps/backend && uv run pytest -q

build:  ## typecheck + production bundle
	npm run build

up:  ## docker compose stack
	docker compose up --build -d
	@echo "frontend -> http://localhost:5173"

down:
	docker compose down -v

reset-db:  ## wipe the dev database and re-seed on next start
	rm -f apps/backend/data/dev.db
	@echo "dev.db removed — next 'make backend' recreates and re-seeds it"

clean:
	rm -rf apps/backend/data apps/frontend/dist node_modules apps/frontend/node_modules

new-tool:  ## make new-tool ID=time-off NAME="Time Off" CATEGORY=ops
	@test -n "$(ID)" || (echo "usage: make new-tool ID=time-off NAME=\"Time Off\" [CATEGORY=ops]" && exit 1)
	cd apps/backend && uv run python scripts/create_tool.py --id $(ID) --name "$(NAME)" --category $(or $(CATEGORY),ops)

psql:  ## only with the Postgres compose profile
	docker compose exec postgres psql -U postgres -d baseplate
