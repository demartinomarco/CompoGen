# syntax=docker/dockerfile:1
#
# generation: prompting (few-shot / CoT / RAG), direct and agentic generation (PLAN §3.1, M1/M4).
# Until M4 moves the in-process agentic tools behind MCP, agentic runs with the CodeBLEU / embedding /
# graph-similarity tools also need the "evaluation" group (+ the PyTorch CPU index, see Docker/README.md).
#
# Build context: backend/; named build context `python-base` (Docker/python-base/Dockerfile, wired by
# compose). The api, generation, search and mcp Dockerfiles share this layout; only the header,
# REQUIREMENT_GROUPS and SERVICE_APP differ (evaluation adds a few build-time steps).
#
# REQUIREMENT_GROUPS: the backend/requirements/<group>.txt files installed on top of the base
# (core + api). M5 adds the gateway dependencies (SQLAlchemy, Alembic, psycopg, redis, slowapi, argon2,
# httpx) to api.txt or to a new group that is then named here (build arg, see compose.yaml).
# PIP_EXTRA_INDEX_URL: set it to https://download.pytorch.org/whl/cpu when a group pulls torch.

# --- the uml_generator wheel (identical in every service image, so it is built once) -----------------
FROM python-base AS wheel
COPY pyproject.toml README.md /src/
COPY src /src/src
RUN pip wheel --no-deps --no-build-isolation --wheel-dir /wheel /src

# --- wheels of the extra dependency groups (git for git+https requirements lives only here) ----------
FROM python-base AS deps
ARG REQUIREMENT_GROUPS="generation"
ARG PIP_EXTRA_INDEX_URL=""
# Large wheels (torch) from slow mirrors: longer socket timeout and more retries (build stage only).
ENV PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10
RUN apt-get update && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
# /wheels/requirements.txt lists the groups' requirements with direct references (`name @ git+...`)
# reduced to the bare name, so the runtime stage installs everything from /wheels without git.
# core/api are part of the resolution so the extra groups get versions compatible with the base.
RUN --mount=type=bind,source=requirements,target=/tmp/requirements \
    set -e; mkdir -p /wheels; : > /wheels/requirements.txt; args=""; \
    for group in $REQUIREMENT_GROUPS; do \
      sed -E 's#^([A-Za-z0-9_.-]+) *@ *.*#\1#' "/tmp/requirements/$group.txt" >> /wheels/requirements.txt; \
      args="$args -r /tmp/requirements/$group.txt"; \
    done; \
    if [ -n "$args" ]; then \
      pip wheel --wheel-dir /wheels -r /tmp/requirements/core.txt -r /tmp/requirements/api.txt $args; \
    fi

# --- runtime -------------------------------------------------------------------------------------------
FROM python-base
RUN --mount=type=bind,from=deps,source=/wheels,target=/wheels \
    pip install --no-index --find-links /wheels -r /wheels/requirements.txt
RUN --mount=type=bind,from=wheel,source=/wheel,target=/wheel \
    pip install --no-deps /wheel/*.whl

# The code uses paths relative to backend/ (resources/prompt, resources/data).
COPY resources/prompt /app/resources/prompt
COPY resources/data /app/resources/data

# Code version recorded with generations (images have no .git checkout), e.g. the commit sha passed
# by compose. Declared last so a new value only rebuilds this layer.
ARG COMPOGEN_CODE_VERSION=unknown
ENV COMPOGEN_CODE_VERSION=${COMPOGEN_CODE_VERSION}
ENV SERVICE_APP=uml_generator.services.generation.app:app
USER compogen
