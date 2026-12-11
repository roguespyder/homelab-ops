.PHONY: backend frontend test lint build

backend:
	cd backend && .venv/bin/python -m uvicorn app.main:app --reload

frontend:
	cd frontend && npm run dev

test:
	cd backend && .venv/bin/python -m pytest -v

lint:
	cd backend && .venv/bin/python -m ruff check .
	cd frontend && npm run lint

build:
	cd frontend && npm run build
