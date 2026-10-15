from __future__ import annotations

"""Client for interacting with LLMs via llama-cpp-python."""

from pathlib import Path
from typing import Any

from uml_generator.domains.inference import GenerationMetadata, GenerationResult, PromptRequest
from uml_generator.domains.models import LlamaCPPParams, ModelConfig
from uml_generator.inference.clients.agentic_tools import normalize_chat_finish_reason
from uml_generator.inference.clients.base import InferenceClient

try:
    from llama_cpp import Llama, LlamaGrammar
except ImportError:  # pragma: no cover
    Llama = Any  # type: ignore[assignment]
    LlamaGrammar = Any  # type: ignore[assignment]


_MODEL_METADATA_KEYS = (
    "general.name",
    "general.basename",
    "general.size_label",
    "general.finetune",
    "general.architecture",
    "general.file_type",
)


def _resolve_model_path(model_path: str) -> str:
    return str(Path(model_path).resolve())


class LlamaCPPClient(InferenceClient):
    """Inference client implementation using llama-cpp-python."""

    def __init__(self):
        """Initialize the LlamaCPPClient with no active model session."""
        self._llm = None
        self._model_path: str | None = None
        self._loaded_model_info: dict[str, Any] | None = None
        self._grammars: dict[str, Any] = {}

    def _create_llm(self, llamacpp_cfg: LlamaCPPParams) -> Any:
        """Create and initialize the Llama instance.

        Args:
            llamacpp_cfg: Configuration parameters for the Llama model.

        Returns:
            An initialized Llama instance.

        Raises:
            ImportError: If llama-cpp-python is not installed.
        """
        print(f"Loading model {llamacpp_cfg.model_path}")

        if Llama is Any:
            raise ImportError(
                "llama_cpp is not installed. Install llama-cpp-python to use LlamaCPPClient."
            )

        # Note: Llama() silently ignores unknown keyword arguments, so chat template options
        # such as enable_thinking cannot be set here. Thinking-capable models (Qwen3) are run
        # with the TEXT prompt format, which bypasses the chat template.
        return Llama(
            model_path=llamacpp_cfg.model_path,
            n_ctx=llamacpp_cfg.n_ctx,
            n_threads=llamacpp_cfg.n_threads,
            last_n_tokens_size=llamacpp_cfg.repeat_last_n,
            n_gpu_layers=-1,
            verbose=False,
        )

    def _describe_loaded_model(self) -> dict[str, Any]:
        metadata = getattr(self._llm, "metadata", None) or {}
        info: dict[str, Any] = {
            "model_path": self._model_path,
            "model_file_size": Path(self._model_path).stat().st_size,
        }
        info.update({key: metadata[key] for key in _MODEL_METADATA_KEYS if key in metadata})
        return info

    def generation_info(self) -> dict[str, Any] | None:
        return self._loaded_model_info

    def _get_grammar(self, params: LlamaCPPParams) -> Any | None:
        """Retrieve or load a grammar for constrained generation.

        Args:
            params: Configuration parameters containing grammar settings.

        Returns:
            The loaded LlamaGrammar instance if enabled, otherwise None.

        Raises:
            ValueError: If grammar constrained generation is enabled but no path is provided.
        """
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
        """Construct generation keyword arguments from LlamaCPPParams.

        Args:
            params: The configuration parameters to map to Llama kwargs.

        Returns:
            A dictionary of keyword arguments for the Llama generate/completion calls.
        """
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
        """Ensure the LLM is loaded and matches the requested model path.

        Args:
            params: Configuration parameters containing the model path.

        Raises:
            ValueError: If the model path is not provided in the parameters.
        """
        if params.model_path is None:
            raise ValueError("llamacpp.model_path is required")

        requested_path = _resolve_model_path(params.model_path)

        if self._llm is None or self._model_path != requested_path:
            if self._llm is not None:
                # free the previous model before loading the next one: two large models
                # would not fit in GPU memory at the same time
                self._llm.close()
                self._llm = None
                self._loaded_model_info = None

            self._llm = self._create_llm(params)
            self._model_path = requested_path
            self._loaded_model_info = self._describe_loaded_model()
            print(f"Loaded model: {self._loaded_model_info}")

        # Every generation must use the model its config asks for. Earlier versions of this
        # client loaded a model once and reused it for all later configs.
        loaded_path = _resolve_model_path(self._llm.model_path)
        if loaded_path != requested_path:
            raise RuntimeError(
                f"Loaded model {loaded_path} does not match requested model {requested_path}"
            )

    def generate(self, config: ModelConfig, request: PromptRequest) -> GenerationResult:
        """Generate a response from the LLM based on the provided prompt or messages.

        Args:
            config: Global model configuration.
            request: The prompt request containing either prompt_text or messages.

        Returns:
            The generation result with the generated text and its stop reason.

        Raises:
            ValueError: If LlamaCPP configuration is missing or if PromptRequest is invalid.
        """
        if config.llamacpp is None:
            raise ValueError("LlamaCPPClient requires config.llamacpp")

        self._ensure_llm(config.llamacpp)
        # Llama reuses the KV cache for the prefix shared with the previous prompt, which can
        # make the output depend on which config ran before; start every generation from scratch.
        self._llm.reset()

        if request.prompt_text is not None:
            response = self._llm(
                prompt=request.prompt_text,
                **self._generation_kwargs(config.llamacpp),
            )
            choice = response["choices"][0]
            return self._result(choice["text"], choice.get("finish_reason"))

        if request.messages is not None:
            response = self._llm.create_chat_completion(
                messages=[
                    {"role": message.role, "content": message.content}
                    for message in request.messages
                ],
                **self._generation_kwargs(config.llamacpp),
            )
            choice = response["choices"][0]
            return self._result(choice["message"]["content"] or "", choice.get("finish_reason"))

        raise ValueError("Invalid PromptRequest.")

    @staticmethod
    def _result(text: str, finish_reason: str | None) -> GenerationResult:
        return GenerationResult(
            text=text,
            metadata=GenerationMetadata(
                stop_reason=normalize_chat_finish_reason(finish_reason),
                raw_finish_reason=finish_reason,
            ),
        )
