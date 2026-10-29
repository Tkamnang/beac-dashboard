.PHONY: install test run ingest-sample export docker
install:
	pip install -r requirements-dev.txt
test:
	pytest -v
run:
	python -m app serve
ingest-sample:
	python -m app ingest data/samples/Statistiques-mensuelles-juin-2026.pdf
export:
	python -m app export
docker:
	docker compose up --build
