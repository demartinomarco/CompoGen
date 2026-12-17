"""LLM judges for the evaluation service and the recalibration CLI (remote only, PLAN rule 10).

The judge prompt, grammar and answer parsing are the ICSA ones (``inference/llm_evaluator.py`` with the
templates in ``resources/prompt/evaluation``). llama.cpp judges go through ``LlamaServerClient`` in external
mode (``LLAMA_CPP_BASE_URL``) with the ICSA decoding settings of the local judges (greedy, at most 8 new
tokens, stop at ".", GBNF ``A: True|False.``) and native thinking disabled. API judges use the ICSA provider
settings (``make_remote_eval_config``).
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, replace
from typing import Protocol

from uml_generator.domains.capabilities import PROVIDER_KEY_VARIABLES
from uml_generator.domains.evaluation_payloads import LLMBinaryResult
from uml_generator.domains.models import LlamaCPPParams, ModelConfig, ModelHost, PromptFormat, TaskType
from uml_generator.env import LLAMA_CPP_BASE_URL_VARIABLE
from uml_generator.inference.llm_evaluator import LLMEvaluator
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.presets.evaluation.llm_judge_configs import (
    EVAL_SEED,
    make_judge_prompt_builder,
    make_remote_eval_config,
    template_root,
)


class Judge(Protocol):
    """What the judge metrics need: one binary decision per (specification, candidate, reference?)."""

    model: str

    def judge(self, specification: str, candidate: str, eval_type: str, reference: str | None = None) -> LLMBinaryResult:
        ...


def make_llamacpp_judge_config(
    model: str,
    *,
    prompt_format: PromptFormat = PromptFormat.CHAT,
    supports_system_prompt: bool = False,
    gcd: bool = True,
) -> ModelConfig:
    """Evaluation config of a judge served by the llama.cpp endpoint.

    Same decoding as the ICSA local judges (``_make_llamacpp_eval_params``), without the in-process
    ``model_path``, and with thinking off (the grammar constrains the output from the first token).
    ``supports_system_prompt=False`` mirrors the ICSA family judges (the system text goes in the user turn).
    """
    return ModelConfig(
        task_type=TaskType.EVALUATION,
        prompt_format=prompt_format,
        model_host=ModelHost.LLAMACPP,
        model=model,
        few_shot_k=0,
        grammar_prompting=False,
        dataset_item="unused-for-evaluation",
        seed=EVAL_SEED,
        supports_system_prompt=supports_system_prompt,
        llamacpp=LlamaCPPParams(
            top_k=1,
            n_ctx=8192,
            temperature=0.0,
            max_new_tokens=8,
            repeat_penalty=1.1,
            repeat_last_n=256,
            stop=["."],
            grammar_constrained_generation=gcd,
            grammar_path=str(template_root / "grammar.gbnf") if gcd else None,
            enable_thinking=False,
            preserve_thinking=False,
        ),
    )


def _optional_api_client(host: ModelHost):
    if not any(os.environ.get(v) for v in PROVIDER_KEY_VARIABLES[host]):
        return None
    if host == ModelHost.OPENAI:
        from uml_generator.inference.clients.chatgpt_client import OpenAIClient

        return OpenAIClient()
    if host == ModelHost.GEMINI:
        from uml_generator.inference.clients.gemini_client import GeminiClient

        return GeminiClient()
    if host == ModelHost.MISTRAL:
        from uml_generator.inference.clients.mistral_client import MistralClient

        return MistralClient()
    return None


_REGISTRY: ProviderRegistry | None = None
_REGISTRY_LOCK = threading.Lock()


def get_provider_registry() -> ProviderRegistry:
    """Process-wide registry of the remote clients configured in the environment."""
    global _REGISTRY
    with _REGISTRY_LOCK:
        if _REGISTRY is None:
            llamacpp = None
            if os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE):
                from uml_generator.inference.clients.llama_server_client import LlamaServerClient

                llamacpp = LlamaServerClient.from_env(
                    enable_thinking=False, preserve_thinking=False, request_timeout=120.0, max_retries=1,
                )
            _REGISTRY = ProviderRegistry(
                llamacpp_client=llamacpp,
                openai_client=_optional_api_client(ModelHost.OPENAI),
                gemini_client=_optional_api_client(ModelHost.GEMINI),
                mistral_client=_optional_api_client(ModelHost.MISTRAL),
            )
        return _REGISTRY


def reset_provider_registry() -> None:
    global _REGISTRY
    with _REGISTRY_LOCK:
        _REGISTRY = None


@dataclass
class RemoteJudge:
    """A judge model with its evaluation config, prompt builder and client registry."""

    model: str
    config: ModelConfig
    registry: ProviderRegistry

    def __post_init__(self) -> None:
        self._evaluator = LLMEvaluator(
            prompt_builder=make_judge_prompt_builder(self.config.prompt_format),
            provider_registry=self.registry,
        )

    @property
    def host(self) -> ModelHost:
        return self.config.model_host

    def judge(self, specification: str, candidate: str, eval_type: str, reference: str | None = None) -> LLMBinaryResult:
        return self._evaluator.judge(
            self.config, specification=specification, candidate=candidate, eval_type=eval_type, reference=reference,
        )

    def prompt(self, specification: str, candidate: str, eval_type: str, reference: str | None = None) -> str:
        request = self._evaluator.build_request(
            self.config, specification=specification, candidate=candidate, eval_type=eval_type, reference=reference,
        )
        return LLMEvaluator._serialize_request(request)


def make_judge(
    model: str,
    host: ModelHost | str = ModelHost.LLAMACPP,
    *,
    registry: ProviderRegistry | None = None,
    prompt_formats: list[PromptFormat] | None = None,
    supports_gcd: bool = True,
    prompt_format: PromptFormat | None = None,
) -> RemoteJudge:
    """Builds a remote judge (llama.cpp endpoint or provider API).

    Args:
        model: The model id (as served / as the provider names it).
        host: The model host.
        registry: Client registry (defaults to the process-wide one from the environment).
        prompt_formats: Formats the model supports (catalog).
        supports_gcd: Whether the endpoint accepts a grammar for this model.
        prompt_format: Judge prompt format. Default for llama.cpp models: the ICSA rule of
            ``make_local_family_eval_config`` (chat for instruction-tuned ``-it-`` models, text otherwise, so
            the ICSA judge calibrations stay valid), falling back to the other format when the catalog says
            the model does not support it.

    Raises:
        ValueError: For hosts without remote support (identity) or without a configured client.
    """
    host = ModelHost(host)
    registry = registry or get_provider_registry()
    if host == ModelHost.LLAMACPP:
        if prompt_format is None:
            prompt_format = PromptFormat.CHAT if "-it-" in model else PromptFormat.TEXT
            if prompt_formats and prompt_format not in prompt_formats:
                prompt_format = PromptFormat.TEXT if prompt_format == PromptFormat.CHAT else PromptFormat.CHAT
        config = make_llamacpp_judge_config(model, prompt_format=prompt_format, gcd=supports_gcd)
    elif host in (ModelHost.OPENAI, ModelHost.GEMINI, ModelHost.MISTRAL):
        config = replace(make_remote_eval_config(host, model))
    else:
        raise ValueError(f"Unsupported judge host: {host.value}")
    if host not in registry.registered_hosts():
        raise ValueError(f"No client configured for judge host {host.value} (endpoint URL or API key missing).")
    return RemoteJudge(model=model, config=config, registry=registry)
