.PHONY: up down logs test test-front scenarios reset scale realm dashboard

up:            ## build and start everything
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api worker bank-sim

test:          ## backend unit + integration tests (real PostgreSQL, database bank_test)
	docker compose run --rm --no-deps -e DATABASE_URL=postgresql+asyncpg://bank:bank@postgres:5432/bank_test migrate pytest -q

test-front:
	docker run --rm -v "$(CURDIR)/frontend:/w" -v bank_fe_nm:/w/node_modules -w /w node:22 sh -c "npm ci --no-audit --no-fund && npx ng test --watch=false"

reset:         ## wipe requests/history, restore limits (re-runnable demo)
	docker compose run --rm migrate python -m app.cli reset

scenarios:     ## replay the 7 acceptance scenarios against the running stack
	python scripts/run_scenarios.py --reset

scale:         ## horizontal scaling demo
	docker compose up -d --scale api=3 --scale worker=3

realm:         ## regenerate keycloak/realm-export.json from backend/app/seed_data.py
	python scripts/generate_realm.py

dashboard:
	python scripts/generate_dashboard.py
