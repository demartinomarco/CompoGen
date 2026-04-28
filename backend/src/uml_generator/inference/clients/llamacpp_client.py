from __future__ import annotations

from pathlib import Path
from typing import Any

from llama_cpp.server.types import grammar

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import LlamaCPPParams, ModelConfig
from uml_generator.inference.clients.base import InferenceClient

try:
    from llama_cpp import Llama, LlamaGrammar
except ImportError:  # pragma: no cover
    Llama = Any  # type: ignore[assignment]


class LlamaCPPClient(InferenceClient):
    def __init__(self):
        self._llm = None
        self.grammar = LlamaGrammar.from_file(Path("./resources/prompt/generation/grammar.gbnf"))

    def _create_llm(self, llamacpp_cfg: LlamaCPPParams) -> Any:
        print("Creating LLM")
        if Llama is Any:
            raise ImportError(
                "llama_cpp is not installed. Install llama-cpp-python to use LlamaCPPClient."
            )

        return Llama(
            model_path=llamacpp_cfg.model_path,
            n_ctx=llamacpp_cfg.n_ctx,
            n_threads=llamacpp_cfg.n_threads,
            last_n_tokens_size=llamacpp_cfg.repeat_last_n,
            n_gpu_layers=-1,
            verbose=False,
            chat_template_kwargs={"enable_thinking": False},
        )

    def _generation_kwargs(self, params: LlamaCPPParams) -> dict[str, Any]:
        return {
            "temperature": params.temperature
            if params.temperature is not None
            else 0.0,
            "top_k": params.top_k,
            "max_tokens": params.max_new_tokens,
            "stop": params.stop,
            "repeat_penalty": params.repeat_penalty,
            "grammar": self.grammar if params.grammar_constrained_generation else None,
        }

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        if not self._llm:
            self._llm = self._create_llm(config.llamacpp)

        print("LLM created")
        if request.prompt_text is not None:
            print("Starting text completion")
            response = self._llm(
                prompt=request.prompt_text,
                **self._generation_kwargs(config.llamacpp),
            )
            print("Text completion done")
            return response["choices"][0]["text"]

        if request.messages is not None:
            response = self._llm.create_chat_completion(
                messages=[
                    {"role": message.role, "content": message.content}
                    for message in request.messages
                ],
                **self._generation_kwargs(config.llamacpp),
            )
            return response["choices"][0]["message"]["content"] or ""

        raise ValueError("Invalid PromptRequest.")
