.PHONY: dev api dashboard test migrate

dev:
	docker compose up -d postgres redis minio

api:
	cd apps/api && uvicorn src.main:app --reload --port 8000

dashboard:
	cd apps/dashboard && npm run dev

test:
	pytest -v

migrate:
	cd apps/api && alembic upgrade head
