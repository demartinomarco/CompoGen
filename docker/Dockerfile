# syntax=docker/dockerfile:1
#
# Replication environment of the CompoGen ICSA 2027 artifact (backend/ + replication-package/).
#
#   VARIANT=cpu   (default) Ubuntu 24.04, CPU-only PyTorch, llama.cpp built for portable x86-64.
#                 Enough for Level 1 (paper analysis) and for generation/judging on CPU.
#   VARIANT=cuda  NVIDIA CUDA 12.8 runtime, CUDA PyTorch, llama.cpp built with CUDA. Needed for the
#                 embedding metrics (4-bit bitsandbytes) and for reasonable generation times.
#
# Build from the repository root (see docker/README.md):
#   docker build -f docker/Dockerfile -t compogen-replication:cpu .
#   docker build -f docker/Dockerfile --build-arg VARIANT=cuda -t compogen-replication:cuda .

ARG VARIANT=cpu

# ---------------------------------------------------------------- build stages
FROM ubuntu:24.04 AS build-cpu
ENV TORCH_INDEX=https://download.pytorch.org/whl/cpu \
    LLAMA_CMAKE_ARGS="-DGGML_NATIVE=OFF"

FROM nvidia/cuda:12.8.1-devel-ubuntu24.04 AS build-cuda
# CUDA architectures: Turing (T4, RTX 20xx) to Hopper (H100) and Blackwell (RTX 50xx, RTX PRO 6000)
ARG CUDA_ARCHITECTURES="75;80;86;89;90;120"
ENV TORCH_INDEX=https://download.pytorch.org/whl/cu128 \
    LLAMA_CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=${CUDA_ARCHITECTURES}"
# no GPU at build time: link against the driver stub
RUN ln -s /usr/local/cuda/lib64/stubs/libcuda.so /usr/local/cuda/lib64/stubs/libcuda.so.1
ENV LIBRARY_PATH=/usr/local/cuda/lib64/stubs

FROM build-${VARIANT} AS build
ENV DEBIAN_FRONTEND=noninteractive PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.12 python3.12-venv python3.12-dev build-essential cmake git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN python3.12 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
RUN pip install --upgrade pip setuptools wheel

# heavy, rarely changing dependencies first (better layer caching)
RUN pip install --index-url ${TORCH_INDEX} torch==2.9.1
# llama-cpp-python compiles llama.cpp from source (the longest step, ~10-25 min)
RUN CMAKE_ARGS="${LLAMA_CMAKE_ARGS}" LD_LIBRARY_PATH=/usr/local/cuda/lib64/stubs:${LD_LIBRARY_PATH} \
    pip install llama-cpp-python==0.3.20

COPY backend/src/requirements.txt /tmp/requirements.txt
COPY replication-package/requirements-analysis.txt /tmp/requirements-analysis.txt
RUN pip install --extra-index-url ${TORCH_INDEX} -r /tmp/requirements.txt -r /tmp/requirements-analysis.txt

# ---------------------------------------------------------------- runtime stages
FROM ubuntu:24.04 AS runtime-cpu
FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04 AS runtime-cuda

FROM runtime-${VARIANT}
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.12 libgomp1 git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/venv /opt/venv

WORKDIR /opt/compogen
COPY backend/ backend/
COPY replication-package/ replication-package/
COPY README.md ./
RUN pip_install() { /opt/venv/bin/pip install --no-deps --no-build-isolation "$@"; } \
    && cd backend && pip_install -e . \
    && chmod -R a+rX /opt/compogen
# NLTK data of notebooks/data_analysis.ipynb (tokenizer, syllable dictionary of textstat): Level 1 runs offline
ENV NLTK_DATA=/opt/nltk_data
RUN /opt/venv/bin/python -m nltk.downloader -q -d /opt/nltk_data punkt_tab cmudict && chmod -R a+rX /opt/nltk_data

# models, working directories and the Hugging Face cache are volumes (see docker/compose.yaml)
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    COMPOGEN_MODELS_DIR=/models \
    COMPOGEN_WORK_DIR=/work \
    HF_HOME=/hf \
    HOME=/tmp
RUN mkdir -p /models /work /hf && chmod 777 /models /work /hf
VOLUME ["/models", "/work", "/hf"]

CMD ["bash", "replication-package/scripts/check_install.sh"]
