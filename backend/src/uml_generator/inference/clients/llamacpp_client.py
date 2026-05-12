from __future__ import annotations

from pathlib import Path
from typing import Any

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import LlamaCPPParams, ModelConfig
from uml_generator.inference.clients.base import InferenceClient

try:
    from llama_cpp import Llama, LlamaGrammar
except ImportError:  # pragma: no cover
    Llama = Any  # type: ignore[assignment]
    LlamaGrammar = Any  # type: ignore[assignment]


class LlamaCPPClient(InferenceClient):
    def __init__(self):
        self._llm = None
        self._model_path: str | None = None
        self._grammars: dict[str, Any] = {}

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

    def _get_grammar(self, params: LlamaCPPParams) -> Any | None:
        if not params.grammar_constrained_generation:
            return None

        if not params.grammar_path:
            raise ValueError(
                "grammar_constrained_generation=True requires llamacpp.grammar_path"
            )

        grammar_path = str(Path(params.grammar_path))

        if grammar_path not in self._grammars:
            self._grammars[grammar_path] = LlamaGrammar.from_file(Path(grammar_path))

        return self._grammars[grammar_path]

    def _generation_kwargs(self, params: LlamaCPPParams) -> dict[str, Any]:
        return {
            "temperature": params.temperature
            if params.temperature is not None
            else 0.0,
            "top_k": params.top_k,
            "max_tokens": params.max_new_tokens,
            "stop": params.stop,
            "repeat_penalty": params.repeat_penalty,
            "grammar": self._get_grammar(params),
        }

    def _ensure_llm(self, params: LlamaCPPParams) -> None:
        if params.model_path is None:
            raise ValueError("llamacpp.model_path is required")

        if self._llm is None or self._model_path != params.model_path:
            self._llm = self._create_llm(params)
            self._model_path = params.model_path

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        if config.llamacpp is None:
            raise ValueError("LlamaCPPClient requires config.llamacpp")

        self._ensure_llm(config.llamacpp)

        if request.prompt_text is not None:
            response = self._llm(
                prompt=request.prompt_text,
                **self._generation_kwargs(config.llamacpp),
            )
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
