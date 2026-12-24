.PHONY: test up down health

test:
	python -m pytest -q

up:
	docker compose up --build -d

down:
	docker compose down

health:
	python -m corroborix.cli health
