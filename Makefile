# Convenience targets for the Docker setup (see Docker/README.md). Plain `docker compose` works too.
#
#   make up             build and start the stack (external LLM endpoint from .env)
#   make up-local-llm   same, with the bundled llm container (CPU)
#   make up-gpu         same, with the CUDA llm container
#   make build-hostnet  build on the host network (broken bridge DNS)
#   make health         GET /health of every Python service from inside the network
#   make down           stop the stack (volumes kept); `make clean` also removes the volumes

COMPOSE ?= docker compose
# Code version baked into the Python images (recorded with generations).
export COMPOGEN_CODE_VERSION ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
LOCAL_LLM := -f compose.yaml -f Docker/compose.local-llm.yaml
GPU := $(LOCAL_LLM) -f Docker/compose.gpu.yaml
SERVICES := api generation evaluation search mcp

.PHONY: config build build-hostnet up up-local-llm up-gpu ps logs health init prebuild-index down clean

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
