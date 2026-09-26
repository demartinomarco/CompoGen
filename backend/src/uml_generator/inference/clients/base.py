from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig


class InferenceClient(ABC):
    @abstractmethod
    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        raise NotImplementedError

    def generation_info(self) -> dict[str, Any] | None:
        """Details of what served the last generation (e.g. the loaded model), if known."""
        return None