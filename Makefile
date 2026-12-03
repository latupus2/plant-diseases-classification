.PHONY: install format lint test data train-fast train-full serve compose

install:
	poetry install
	poetry run pre-commit install

format:
	poetry run black .
	poetry run isort .
	poetry run pre-commit run prettier --all-files

lint:
	poetry run pre-commit run -a

test:
	poetry run pytest -q

data:
	poetry run pdc prepare-data

train-fast:
	poetry run pdc train --config_name=train/fast

train-full:
	poetry run pdc train --config_name=train/full

compose:
	docker compose -f deploy/docker-compose.yml up --build
