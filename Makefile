VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
IC05 := $(VENV)/bin/ic05

.PHONY: help up down logs psql install test scrape-liens scrape-films nettoyer analyser notebook clean

help:
	@echo "Cibles disponibles :"
	@echo "  make up             - démarre Postgres + Adminer (docker compose)"
	@echo "  make down           - arrête les conteneurs"
	@echo "  make logs           - logs des conteneurs"
	@echo "  make psql           - ouvre un shell psql dans le conteneur db"
	@echo "  make install        - crée le venv Python et installe le package ic05"
	@echo "  make test           - lance les tests unitaires (pytest)"
	@echo "  make scrape-liens   - collecte les liens de films d'une décennie (DECENNIE=2010s)"
	@echo "  make scrape-films   - scrape le détail des films depuis les liens en attente"
	@echo "  make nettoyer       - nettoie et charge les données brutes dans Postgres"
	@echo "  make analyser       - lance toutes les analyses (figures + graphes réseau)"
	@echo "  make notebook       - lance Jupyter Lab sur notebooks/"
	@echo "  make clean          - arrête les conteneurs et supprime le volume Postgres"

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f

psql:
	docker compose exec db psql -U $${POSTGRES_USER:-ic05} -d $${POSTGRES_DB:-ic05}

$(VENV)/bin/python:
	python3 -m venv $(VENV)

install: $(VENV)/bin/python
	$(PIP) install -U pip
	$(PIP) install -e ".[dev]"

test: install
	$(VENV)/bin/pytest -q

DECENNIE ?= 2010s

scrape-liens: install
	$(IC05) collecte-liens --decennie $(DECENNIE)

scrape-films: install
	$(IC05) collecte-films

nettoyer: install
	$(IC05) nettoyer

analyser: install
	$(IC05) analyser

notebook: install
	$(VENV)/bin/jupyter lab notebooks/

clean:
	docker compose down -v
