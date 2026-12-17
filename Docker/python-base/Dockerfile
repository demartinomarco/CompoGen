# syntax=docker/dockerfile:1
#
# Shared base of the Python service images (api, generation, evaluation, search, mcp).
#
# Build context: backend/. Compose builds it as the `python-base` service and hands it to the service
# Dockerfiles as the named build context `python-base` (`additional_contexts: service:python-base`), so the
# Python runtime and the dependency layers shared by every service (requirements/core.txt + api.txt) exist
# once on disk. Outside compose:
#   docker build -f Docker/python-base/Dockerfile -t compogen/python-base backend
#   docker build -f Docker/api/Dockerfile --build-context python-base=docker-image://compogen/python-base backend
#
# Contents: Python 3.12 slim, an unprivileged `compogen` user, a virtualenv in /opt/venv with the core and
# HTTP dependencies, and the default command / healthcheck of a FastAPI service. No source code (each
# service image installs the package last, so code changes don't invalidate the dependency layers) and no
# llama-cpp-python / sentence-transformers / transformers (PLAN rule 10).
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    # uvicorn reads UVICORN_* variables for its CLI options.
    UVICORN_HOST=0.0.0.0 \
    UVICORN_PORT=8000 \
    # Set by every service image, e.g. uml_generator.services.api.app:app
    SERVICE_APP=""

RUN groupadd --system --gid 10001 compogen \
 && useradd --system --uid 10001 --gid compogen --create-home --home-dir /home/compogen compogen \
 && python -m venv "$VIRTUAL_ENV" \
 && mkdir -p /app /data/embedding-cache /data/calibrations /data/model-catalog \
 && chown -R compogen:compogen /app /data

COPY requirements/core.txt requirements/api.txt /tmp/requirements/
RUN pip install -r /tmp/requirements/core.txt -r /tmp/requirements/api.txt

WORKDIR /app
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('UVICORN_PORT', '8000'), timeout=4)"]

CMD ["sh", "-c", "exec uvicorn \"$SERVICE_APP\""]
