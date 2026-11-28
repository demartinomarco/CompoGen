# Convenience targets for the Docker setup (see Docker/README.md). Plain `docker compose` works too.
#
#   make up             build and start the stack (external LLM endpoint from .env)
#   make up-local-llm   same, with the bundled llm container (CPU)
#   make up-gpu         same, with the CUDA llm container
#   make build-hostnet  build on the host network (broken bridge DNS)
#   make health         GET /health of every Python service from inside the network
#   make down           stop the stack (volumes kept); `make clean` also removes the volumes
#   make e2e            end-to-end smoke test against the running stack (E2E_LLM=1: also generation)
#   make icsa-check     ICSA artifact check: prompt goldens + paper analysis reproduced from results.tar.gz
#   make icsa-smoke     ICSA run_smoke_test in a clean clone (needs MODELS_DIR with the GGUFs, Mistral key)

COMPOSE ?= docker compose
# Code version baked into the Python images (recorded with generations).
export COMPOGEN_CODE_VERSION ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
LOCAL_LLM := -f compose.yaml -f Docker/compose.local-llm.yaml
GPU := $(LOCAL_LLM) -f Docker/compose.gpu.yaml
SERVICES := api generation evaluation search mcp
PYTHON ?= $(CURDIR)/.venv/bin/python
SMOKE_DIR ?= /tmp/compogen-smoke

.PHONY: config build build-hostnet up up-local-llm up-gpu ps logs health init prebuild-index down clean \
	e2e icsa-check icsa-smoke

config:
	$(COMPOSE) config --quiet && echo "compose.yaml is valid"

build:
	$(COMPOSE) build

# Build on the host network (hosts whose bridge-network DNS is broken, see Docker/README.md).
build-hostnet:
	COMPOGEN_BUILD_NETWORK=host docker buildx bake -f compose.yaml --allow network.host

up:
	$(COMPOSE) up -d --build

up-local-llm:
	$(COMPOSE) $(LOCAL_LLM) up -d --build

up-gpu:
	$(COMPOSE) $(GPU) up -d --build

ps:
	$(COMPOSE) ps -a

logs:
	$(COMPOSE) logs -f --tail=100

health:
	@for s in $(SERVICES); do \
	  printf '%-11s ' $$s; \
	  $(COMPOSE) exec -T $$s python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())" \
	    || echo unhealthy; \
	done

# Re-run the one-shot init job (migrations, seeding). The search service indexes at startup.
init:
	$(COMPOSE) up --no-deps init-db

# Optional explicit prebuild of the search index (compose profile prebuild-index).
prebuild-index:
	$(COMPOSE) --profile prebuild-index up --no-deps init-search

down:
	$(COMPOSE) down

clean:
	$(COMPOSE) down --volumes --remove-orphans

# End-to-end smoke test through the web BFF (Docker/e2e.sh). Generation steps only with E2E_LLM=1.
e2e:
	Docker/e2e.sh

# ICSA artifact check (backend/script/icsa_check.py); needs the analysis group:
#   .venv/bin/pip install -r backend/requirements/analysis.txt
icsa-check:
	cd backend && $(PYTHON) script/icsa_check.py

# ICSA smoke test (in-process llama.cpp + Mistral) from a clean clone of the committed HEAD, as the backend
# README describes. MODELS_DIR: directory with the GGUF files; the Mistral key comes from ./.env.
icsa-smoke:
	@test -n "$(MODELS_DIR)" || { echo "set MODELS_DIR=/path/to/gguf/models"; exit 1; }
	@test ! -e $(SMOKE_DIR) || { echo "$(SMOKE_DIR) exists; remove it or set SMOKE_DIR"; exit 1; }
	git clone -q $(CURDIR) $(SMOKE_DIR)
	cd $(SMOKE_DIR)/backend && python3.12 -m venv .venv && .venv/bin/pip install -q -e . \
	  && ln -s $(abspath $(MODELS_DIR)) models \
	  && COMPOGEN_ENV_FILE=$(CURDIR)/.env .venv/bin/python -m uml_generator.tools.run_smoke_test $(SMOKE_ARGS)
