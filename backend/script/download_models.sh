#!/usr/bin/env bash

# Array of model IDs (or whatever vars you need)
REPOS=(
  "google/gemma-3-4b-it-qat-q4_0-gguf"
  "google/gemma-3-4b-pt-qat-q4_0-gguf"
  "google/gemma-3-12b-it-qat-q4_0-gguf"
  "google/gemma-3-12b-pt-qat-q4_0-gguf"
  "google/gemma-3-27b-it-qat-q4_0-gguf"
  "google/gemma-3-27b-pt-qat-q4_0-gguf"
  "unsloth/Qwen3-4B-GGUF"
  "unsloth/Qwen3-8B-GGUF"
  "unsloth/Qwen3-14B-GGUF"
  "unsloth/Qwen3-32B-GGUF"
)

MODELS=(
  "gemma-3-4b-it-q4_0.gguf"
  "gemma-3-4b-pt-q4_0.gguf"
  "gemma-3-12b-it-q4_0.gguf"
  "gemma-3-12b-pt-q4_0.gguf"
  "gemma-3-27b-it-q4_0.gguf"
  "gemma-3-27b-pt-q4_0.gguf"
  "Qwen3-4B-Q4_K_M.gguf"
  "Qwen3-8B-Q4_K_M.gguf"
  "Qwen3-14B-Q4_K_M.gguf"
  "Qwen3-32B-Q4_K_M.gguf"
)

for i in "${!REPOS[@]}"; do
  hf download --local-dir models "${REPOS[i]}" "${MODELS[i]}"
done
