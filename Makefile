# Atalhos para o docker compose
# Usem assim: make <alvo> 

.PHONY: help up down restart ps logs shell-backend shell-db shell-redis shell-frontend psql redis-cli test test-unit test-integration test-e2e test-all test-watch test-coverage

help:  ## lista os alvos disponíveis
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

up:  ## sobe todos os serviços em background
	docker compose -f docker-compose.yml up -d --build

down:  ## derruba os serviços (mantém os volumes)
	docker compose down

restart:  ## reinicia o backend
	docker compose restart backend

ps:  ## status dos containers
	docker compose ps

logs:  ## acompanha os logs do backend
	docker compose logs -f backend

shell-backend:  ## terminal dentro do container do backend
	docker compose exec backend sh

shell-db:  ## terminal dentro do container do Postgres
	docker compose exec db sh

psql:  ## cliente psql conectado ao banco (usa as variáveis do próprio container)
	docker compose exec db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

shell-redis:  ## terminal dentro do container do Redis
	docker compose exec redis sh

redis-cli:  ## redis-cli conectado ao Redis do compose
	docker compose exec redis redis-cli

shell-frontend:  ## terminal dentro do container do frontend
	docker compose exec frontend sh

# A suíte da equipe (src/backend/tests) roda dentro do contêiner. A suíte T01-T12 e os
# testes de segurança (tests/) rodam no host: a pasta tests/ não é copiada para a imagem.
PYTHON ?= python

test:  ## suíte da equipe (src/backend/tests) dentro do contêiner do backend
	docker compose exec backend pytest tests -v

test-unit:  ## testes unitários T01-T04 (no host)
	$(PYTHON) -m pytest tests/unit -v

test-integration:  ## testes de integração T07-T15 (no host)
	$(PYTHON) -m pytest tests/integration -v

test-e2e:  ## testes de segurança E2E contra a stack no ar (no host)
	SEALAUTH_E2E=1 SEALAUTH_API_URL=https://localhost:8443 $(PYTHON) -m pytest tests/security -v -rs

test-all:  ## T01-T12 e E2E (no host)
	SEALAUTH_E2E=1 SEALAUTH_API_URL=https://localhost:8443 $(PYTHON) -m pytest tests -v -rs

test-watch:  ## roda testes em modo watch 
	docker compose exec backend pytest-watch

test-coverage:  ## gera relatório de cobertura de testes
	docker compose exec backend pytest --cov=. --cov-report=html --cov-report=term-missing
