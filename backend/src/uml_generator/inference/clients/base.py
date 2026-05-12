from __future__ import annotations

from abc import ABC, abstractmethod

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig


class InferenceClient(ABC):
    @abstractmethod
    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        raise NotImplementedError