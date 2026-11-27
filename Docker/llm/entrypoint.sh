#!/bin/sh
# Entrypoint of the bundled llm container: checks the settings, fills in defaults for the variables the
# llama-swap config uses (${env.*} macros) and starts llama-swap.
#
# LLM_CONFIG selects another config file (e.g. one mounted from the host); the default is the template
# baked into the image (Docker/llm/config.yaml).
set -eu

if [ -z "${LLAMA_CPP_API_KEY:-}" ]; then
  echo "compogen-llm: LLAMA_CPP_API_KEY is empty; set it in .env (it protects the endpoint)." >&2
  exit 64
fi

export LLM_MODELS_DIR="${LLM_MODELS_DIR:-/models}"
export LLM_CHAT_MODEL_FILE="${LLM_CHAT_MODEL_FILE:-Qwen3.5-9B-Q4_K_M.gguf}"
export LLM_CHAT_CTX_SIZE="${LLM_CHAT_CTX_SIZE:-32768}"
export LLM_EMBEDDING_MODEL_FILE="${LLM_EMBEDDING_MODEL_FILE:-embeddinggemma-300M-Q8_0.gguf}"
export LLM_EMBEDDING_CTX_SIZE="${LLM_EMBEDDING_CTX_SIZE:-2048}"
# Layers offloaded to the GPU: 0 for the CPU image; e.g. 999 (all) with the cuda image.
export LLM_GPU_LAYERS="${LLM_GPU_LAYERS:-0}"
export LLM_THREADS="${LLM_THREADS:--1}"
CONFIG="${LLM_CONFIG:-/app/config.yaml}"

for file in "$LLM_CHAT_MODEL_FILE" "$LLM_EMBEDDING_MODEL_FILE"; do
  if [ ! -f "$LLM_MODELS_DIR/$file" ]; then
    echo "compogen-llm: warning: $LLM_MODELS_DIR/$file not found; requests for that model will fail" \
         "(put the GGUF file in ./models or set LLM_*_MODEL_FILE)." >&2
  fi
done

/app/llama-swap -config "$CONFIG" -validate >/dev/null
exec /app/llama-swap -config "$CONFIG" -listen ":8080" "$@"
