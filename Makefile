# Con Docker Desktop instalado pero apagado, el contexto activo puede no responder.
# En ese caso: make servicios DOCKER="docker --context default"
DOCKER ?= docker

COMPOSE = $(DOCKER) compose
COPIA ?= data/observatorio.dump
TABLAS = releases datasets cells grids overlays places
EN_BASE = $(COMPOSE) exec -T db sh -c

.PHONY: ayuda docker copia restaurar instalar servicios datos validar api web pruebas construir parar

ayuda:  ## Muestra esta lista
	@grep -hE '^[a-z]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 14

docker:  ## Construye y arranca todo en contenedores: http://localhost:8088
	$(COMPOSE) up -d --build --wait

copia:  ## Guarda los datos procesados en data/observatorio.dump, sin cuentas ni escenarios
	$(EN_BASE) 'pg_dump -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -Fc --no-owner $(TABLAS:%=-t %)' > $(COPIA)
	@ls -lh $(COPIA)

restaurar:  ## Carga data/observatorio.dump en la base (por ejemplo, en un servidor nuevo)
	$(COMPOSE) up -d --wait db
	$(EN_BASE) 'psql -q -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "CREATE EXTENSION IF NOT EXISTS postgis" -c "CREATE EXTENSION IF NOT EXISTS unaccent" && pg_restore -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" --clean --if-exists --no-owner --single-transaction' < $(COPIA)

instalar:  ## Instala las dependencias de Python y de la web
	cd backend && uv sync
	cd frontend && pnpm install

servicios:  ## Arranca PostGIS y Redis
	$(COMPOSE) up -d --wait db redis

datos: servicios  ## Descarga, procesa y carga los datos abiertos
	cd backend && uv run python -m pipeline.build

validar:  ## Recalcula la validación sin tocar la base
	cd backend && uv run python -m pipeline.build --solo-validar

api:  ## Arranca la API en el puerto 8010
	cd backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 8010

web:  ## Arranca la web en http://localhost:5180
	cd frontend && pnpm dev

pruebas:  ## Pruebas, revisión de código y tipos
	cd backend && uv run pytest -q && uv run ruff check . --select F,E9
	cd frontend && pnpm exec tsc --noEmit

construir:  ## Compila la web en frontend/dist
	cd frontend && pnpm build

parar:  ## Detiene los contenedores sin borrar los datos
	$(COMPOSE) stop
