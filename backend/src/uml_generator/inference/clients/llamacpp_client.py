from __future__ import annotations

from typing import Any

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient

try:
    from llama_cpp import Llama
except ImportError:  # pragma: no cover
    Llama = Any  # type: ignore[assignment]


class LlamaCPPClient(InferenceClient):
    def __init__(self) -> None:
        self._cache: dict[str, Any] = {}

    def _get_llm(self, config: ModelConfig) -> Any:
        llamacpp_cfg = config.llamacpp
        if llamacpp_cfg is None or llamacpp_cfg.model_path is None:
            raise ValueError("Missing llama.cpp config or model_path.")

        # if Llama is Any:
        #     raise ImportError(
        #         "llama_cpp is not installed. Install llama-cpp-python to use LlamaCPPClient."
        #     )

        # model_path = llamacpp_cfg.model_path
        # if model_path not in self._cache:
        #     self._cache[model_path] = Llama(
        #         model_path=model_path,
        #         n_ctx=llamacpp_cfg.n_ctx or 4096,
        #         n_threads=llamacpp_cfg.n_threads,
        #     )
        # return self._cache[model_path]

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        llm = self._get_llm(config)
        llamacpp_cfg = config.llamacpp
        if llamacpp_cfg is None:
            raise ValueError("Missing llama.cpp params.")

        temperature = (
            llamacpp_cfg.temperature if llamacpp_cfg.temperature is not None else 0.0
        )

        if request.prompt_text is not None:
            return "text completion letsgooo"
            response = llm(
                prompt=request.prompt_text,
                temperature=temperature,
                top_k=llamacpp_cfg.top_k,
                max_tokens=llamacpp_cfg.max_new_tokens,
                stop=llamacpp_cfg.stop,
                repeat_penalty=llamacpp_cfg.repeat_penalty,
                repeat_last_n=llamacpp_cfg.repeat_last_n,
            )
            return response["choices"][0]["text"]

        if request.messages is not None:
            return "chat mode yuhuu"
            response = llm.create_chat_completion(
                messages=[
                    {"role": message.role, "content": message.content}
                    for message in request.messages
                ],
                temperature=temperature,
                top_k=llamacpp_cfg.top_k,
                max_tokens=llamacpp_cfg.max_new_tokens,
                stop=llamacpp_cfg.stop,
            )
            content = response["choices"][0]["message"]["content"]
            return content if content is not None else ""

        raise ValueError("Invalid PromptRequest.")
