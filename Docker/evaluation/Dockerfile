# syntax=docker/dockerfile:1
#
# evaluation: syntactic / semantic / structural metrics, heuristics, calibration registry (PLAN §3.1, M3).
#
# Same layout as Docker/api/Dockerfile, plus:
# - torch comes from the PyTorch CPU index (no CUDA wheels; graph similarity only does CPU matrix work);
# - isographs is a git dependency, built into a wheel in the `deps` stage (git never reaches the runtime);
# - the ICSA calibration tables are extracted from results.tar.gz into /app/results (M3 registry);
# - a build-time check that CodeBLEU's tree-sitter grammar loads. The grammars ship as wheels
#   (tree-sitter-python) and the code uses no NLTK data, so nothing is downloaded at build or run time.
# No model weights: embeddings and LLM judges go through the remote endpoint (PLAN rule 10).

# --- the uml_generator wheel (identical in every service image, so it is built once) -----------------
FROM python-base AS wheel
COPY pyproject.toml README.md /src/
COPY src /src/src
RUN pip wheel --no-deps --no-build-isolation --wheel-dir /wheel /src

# --- wheels of the extra dependency groups (git for git+https requirements lives only here) ----------
FROM python-base AS deps
ARG REQUIREMENT_GROUPS="evaluation"
ARG PIP_EXTRA_INDEX_URL="https://download.pytorch.org/whl/cpu"
# Large wheels (torch) from slow mirrors: longer socket timeout and more retries (build stage only).
ENV PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10
RUN apt-get update && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,source=requirements,target=/tmp/requirements \
    set -e; mkdir -p /wheels; : > /wheels/requirements.txt; args=""; \
    for group in $REQUIREMENT_GROUPS; do \
      sed -E 's#^([A-Za-z0-9_.-]+) *@ *.*#\1#' "/tmp/requirements/$group.txt" >> /wheels/requirements.txt; \
      args="$args -r /tmp/requirements/$group.txt"; \
    done; \
    if [ -n "$args" ]; then \
      pip wheel --wheel-dir /wheels -r /tmp/requirements/core.txt -r /tmp/requirements/api.txt $args; \
    fi

# --- calibration tables from the replication archive --------------------------------------------------
FROM python-base AS results
RUN --mount=type=bind,source=results.tar.gz,target=/tmp/results.tar.gz \
    mkdir -p /results && tar -xzf /tmp/results.tar.gz -C / \
      --wildcards 'results/evaluation/calibration_*.csv' \
      results/icsa2027/calibration_selection.csv \
      results/generation/eval_heuristics_groundtruth.csv

# --- runtime -------------------------------------------------------------------------------------------
FROM python-base
RUN --mount=type=bind,from=deps,source=/wheels,target=/wheels \
    pip install --no-index --find-links /wheels -r /wheels/requirements.txt
RUN --mount=type=bind,from=wheel,source=/wheel,target=/wheel \
    pip install --no-deps /wheel/*.whl

# Fail the build if the CodeBLEU parser can't load its grammar.
RUN python -c "from codebleu import calc_codebleu; calc_codebleu(['def f(x):\n    return x'], ['def f(y):\n    return y'], lang='python')"

COPY resources/prompt /app/resources/prompt
COPY resources/data /app/resources/data
COPY --from=results /results /app/results

# Code version recorded with generations (images have no .git checkout), e.g. the commit sha passed
# by compose. Declared last so a new value only rebuilds this layer.
ARG COMPOGEN_CODE_VERSION=unknown
ENV COMPOGEN_CODE_VERSION=${COMPOGEN_CODE_VERSION}
ENV SERVICE_APP=uml_generator.services.evaluation.app:app
USER compogen
