"""Smoke test of the remote llama.cpp endpoint (llama-server / llama-swap).

Checks, with the project's own clients, that the endpoint in `LLAMA_CPP_BASE_URL` /
`LLAMA_CPP_API_KEY` supports what the services need (PLAN §3.2):

1. `GET /v1/models` lists the chat and embedding models;
2. a short chat completion;
3. a chat completion with grammar-constrained decoding (the GBNF grammar in
   `resources/prompt/generation/grammar.gbnf`, sent in the request `grammar` field), whose output
   must parse with the project's PlantUML parser;
4. a text completion (`/v1/completions`) with the same grammar;
5. that the grammar is enforced (an off-topic prompt still yields `@startuml ...`), on both paths;
6. an embedding call (`/v1/embeddings`) through `RemoteEmbeddingClient`.

Run from `backend/`:

    python script/smoke_test_llm_endpoint.py --chat-model qwen3.5-9b --embedding-model embeddinggemma-2

Secrets are read from the project `.env` (or `COMPOGEN_ENV_FILE`) and never printed; the endpoint
URL is not printed either.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
from dataclasses import replace
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import requests

from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.env import load_project_env
from uml_generator.evalutation.embedding_cache import EmbeddingVectorCache
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Parser
from uml_generator.inference.clients.llama_server_client import (
    LLAMA_CPP_API_KEY_VARIABLE,
    LLAMA_CPP_BASE_URL_VARIABLE,
    LlamaServerClient,
    normalize_openai_base_url,
)
from uml_generator.inference.clients.remote_embedding_client import RemoteEmbeddingClient
from uml_generator.domains.inference import ChatMessage, PromptRequest
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
    PromptContext,
)
from uml_generator.storage.dataset_store import get_dataset_item

TEMPLATE_ROOT = Path("resources/prompt/generation")
GRAMMAR_PATH = TEMPLATE_ROOT / "grammar.gbnf"
DATASET_ITEM = "se2_exams/20200904"


def _config(model: str, prompt_format: PromptFormat, *, gcd: bool, max_tokens: int) -> ModelConfig:
    return ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=prompt_format,
        model_host=ModelHost.LLAMACPP,
        model=model,
        few_shot_k=0,
        grammar_prompting=True,
        dataset_item=DATASET_ITEM,
        seed=21,
        supports_system_prompt=True,
        llamacpp=LlamaCPPParams(
            temperature=0.0,
            top_k=1,
            max_new_tokens=max_tokens,
            grammar_constrained_generation=gcd,
            grammar_path=str(GRAMMAR_PATH),
            enable_thinking=False,
            preserve_thinking=False,
        ),
    )


def _prompt(config: ModelConfig) -> PromptRequest:
    item = get_dataset_item(config.dataset_item)
    if item is None:
        raise KeyError(f"Dataset item {config.dataset_item} not found (run from backend/).")
    builder_cls = (
        JinjaChatPromptBuilder if config.prompt_format == PromptFormat.CHAT else JinjaTextPromptBuilder
    )
    template = "chat.jsonl.jinja" if config.prompt_format == PromptFormat.CHAT else "completion.md.jinja"
    builder = builder_cls(template_path=TEMPLATE_ROOT / template, grammar_path=GRAMMAR_PATH)
    return builder.build(
        PromptContext(
            task_type=TaskType.GENERATION,
            prompt_format=config.prompt_format,
            variables={
                "data": [{"id": 1, "specifications": item.specification_text, "component": None}]
            },
        ),
        config,
    )


def _check_diagram(text: str) -> str:
    diagram = PlantUMLExtractor.extract(text)
    graph = Parser(text=diagram).parse().to_graph()
    return f"parsed: {len(graph.node_names)} nodes, {len(text)} chars"


def _redact(text: str, *secrets: str | None) -> str:
    """Removes the endpoint URL and the token from an error message (e.g. connection errors)."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "<redacted>")
    if secrets and secrets[0]:
        host = urlsplit(secrets[0]).hostname
        if host:
            text = text.replace(host, "<redacted-host>")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chat-model", default="qwen3.5-9b")
    parser.add_argument("--embedding-model", default="embeddinggemma-2")
    parser.add_argument("--max-tokens", type=int, default=1024)
    args = parser.parse_args()

    env_file = load_project_env()
    print(f".env loaded: {env_file is not None}")
    base_url = os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
    api_key = os.environ.get(LLAMA_CPP_API_KEY_VARIABLE)
    if not base_url:
        print(f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set.")
        return 2

    results: list[tuple[str, bool, float, str]] = []

    def run(name: str, check: Callable[[], str]) -> None:
        start = time.perf_counter()
        try:
            detail = check()
            ok = True
        except Exception as exc:  # noqa: BLE001 - report every failure and continue
            detail = _redact(f"{type(exc).__name__}: {exc}", base_url, api_key)[:300]
            if os.environ.get("SMOKE_TEST_TRACEBACK"):
                traceback.print_exc()
            ok = False
        elapsed = time.perf_counter() - start
        results.append((name, ok, elapsed, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} ({elapsed:.2f}s): {detail}", flush=True)

    def list_models() -> str:
        response = requests.get(
            f"{normalize_openai_base_url(base_url)}/models",
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            timeout=30,
        )
        response.raise_for_status()
        ids = sorted(model["id"] for model in response.json().get("data", []))
        missing = [m for m in (args.chat_model, args.embedding_model) if m not in ids]
        if missing:
            raise RuntimeError(f"models not listed: {missing}; listed: {ids}")
        return f"{len(ids)} models: {', '.join(ids)}"

    client = LlamaServerClient.from_env(request_timeout=600.0)

    def chat() -> str:
        config = _config(args.chat_model, PromptFormat.CHAT, gcd=False, max_tokens=32)
        result = client.generate(
            config,
            PromptRequest(
                messages=[ChatMessage(role="user", content="Reply with the single word OK.")]
            ),
        )
        info = client.generation_info() or {}
        return (
            f"output={result.text.strip()[:40]!r}, stop={result.metadata.stop_reason.value}, "
            f"served_model={info.get('served_model')!r}"
        )

    def chat_gcd() -> str:
        config = _config(args.chat_model, PromptFormat.CHAT, gcd=True, max_tokens=args.max_tokens)
        result = client.generate(config, _prompt(config))
        return f"{_check_diagram(result.text)}, stop={result.metadata.stop_reason.value}"

    def text_gcd() -> str:
        config = _config(args.chat_model, PromptFormat.TEXT, gcd=True, max_tokens=args.max_tokens)
        config = replace(config, supports_system_prompt=False)
        result = client.generate(config, _prompt(config))
        return f"{_check_diagram(result.text)}, stop={result.metadata.stop_reason.value}"

    def grammar_enforced(prompt_format: PromptFormat) -> Callable[[], str]:
        # An off-topic prompt: without the grammar the model would answer in prose, so a
        # parsable diagram shows that the server applied the `grammar` field.
        def check() -> str:
            config = _config(args.chat_model, prompt_format, gcd=True, max_tokens=256)
            prompt = "Write a short poem about the sea."
            request = (
                PromptRequest(messages=[ChatMessage(role="user", content=prompt)])
                if prompt_format == PromptFormat.CHAT
                else PromptRequest(prompt_text=prompt + "\n")
            )
            result = client.generate(config, request)
            if "@startuml" not in result.text:
                raise RuntimeError(f"grammar not applied, output: {result.text[:80]!r}")
            return f"output starts with {result.text.strip()[:20]!r}"

        return check

    def embeddings() -> str:
        embedder = RemoteEmbeddingClient.from_env(
            args.embedding_model, cache=EmbeddingVectorCache()
        )
        vectors = embedder.encode(
            ["[Order Service] -- Payment_I", "[Payment Service] --( Payment_I", "a cat"],
            normalize_embeddings=True,
        )
        close = float(vectors[0] @ vectors[1])
        far = float(vectors[0] @ vectors[2])
        query = embedder.embed_query("online shop with payments")
        if not close > far:
            raise RuntimeError(f"related texts are not closer: {close:.3f} <= {far:.3f}")
        return f"dim={vectors.shape[1]}, cos(related)={close:.3f}, cos(unrelated)={far:.3f}, query dim={query.shape[0]}"

    run("GET /v1/models", list_models)
    run(f"chat completion ({args.chat_model})", chat)
    run(f"chat completion + GCD ({args.chat_model})", chat_gcd)
    run(f"text completion + GCD ({args.chat_model})", text_gcd)
    run(f"chat grammar enforced on off-topic prompt ({args.chat_model})", grammar_enforced(PromptFormat.CHAT))
    run(f"text grammar enforced on off-topic prompt ({args.chat_model})", grammar_enforced(PromptFormat.TEXT))
    run(f"embeddings ({args.embedding_model})", embeddings)

    failed = [name for name, ok, _, _ in results if not ok]
    print(f"{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
