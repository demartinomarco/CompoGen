# syntax=docker/dockerfile:1
#
# llm (optional, compose profile `local-llm`): llama-swap in front of llama.cpp's llama-server
# (PLAN §3.2). OpenAI-compatible chat, text completion (GBNF grammars) and embeddings on port 8080,
# protected by LLAMA_CPP_API_KEY. GGUF files are mounted from ./models (never baked into the image).
#
# Build context: Docker/llm/. The upstream llama-swap images bundle a matching llama-server build:
#   LLAMA_SWAP_TAG=cpu   (default) CPU only
#   LLAMA_SWAP_TAG=cuda  NVIDIA GPUs (needs the NVIDIA Container Toolkit; see Docker/compose.gpu.yaml)
# Other upstream tags (vulkan, intel, musa, a pinned v<N>-<variant>) work the same way.
ARG LLAMA_SWAP_IMAGE=ghcr.io/mostlygeek/llama-swap
ARG LLAMA_SWAP_TAG=cpu
FROM ${LLAMA_SWAP_IMAGE}:${LLAMA_SWAP_TAG}

COPY config.yaml /app/config.yaml
COPY entrypoint.sh /usr/local/bin/compogen-llm-entrypoint
RUN chmod 0755 /usr/local/bin/compogen-llm-entrypoint && mkdir -p /models

EXPOSE 8080
# llama-swap's own /health answers without loading a model and without the API key.
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
  CMD ["curl", "-fsS", "http://127.0.0.1:8080/health"]

ENTRYPOINT ["/usr/local/bin/compogen-llm-entrypoint"]
