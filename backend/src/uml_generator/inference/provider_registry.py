from __future__ import annotations

from dataclasses import dataclass

from uml_generator.domains.models import ModelConfig, ModelHost
from uml_generator.inference.clients.base import InferenceClient


@dataclass
class ProviderRegistry:
    llamacpp_client: InferenceClient | None = None
    openai_client: InferenceClient | None = None
    gemini_client: InferenceClient | None = None
    mistral_client: InferenceClient | None = None

    def get_client(self, config: ModelConfig) -> InferenceClient:
        if config.model_host == ModelHost.LLAMACPP and self.llamacpp_client is not None:
            return self.llamacpp_client
        if config.model_host == ModelHost.OPENAI and self.openai_client is not None:
            return self.openai_client
        if config.model_host == ModelHost.GEMINI and self.gemini_client is not None:
            return self.gemini_client
        if config.model_host == ModelHost.MISTRAL and self.mistral_client is not None:
            return self.mistral_client

        raise ValueError(
            f"No inference client registered for model host {config.model_host}."
        )

    def registered_hosts(self) -> list[ModelHost]:
        hosts: list[ModelHost] = []

        if self.llamacpp_client is not None:
            hosts.append(ModelHost.LLAMACPP)
        if self.openai_client is not None:
            hosts.append(ModelHost.OPENAI)
        if self.gemini_client is not None:
            hosts.append(ModelHost.GEMINI)
        if self.mistral_client is not None:
            hosts.append(ModelHost.MISTRAL)

        return hosts
