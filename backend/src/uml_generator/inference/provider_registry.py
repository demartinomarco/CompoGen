from __future__ import annotations

from dataclasses import dataclass

from uml_generator.domains.models import ModelConfig, ModelHost
from uml_generator.inference.clients.base import InferenceClient


@dataclass
class ProviderRegistry:
    """A registry that stores and provides access to various inference clients.

    Attributes:
        llamacpp_client (InferenceClient | None): Client for llama.cpp providers.
        openai_client (InferenceClient | None): Client for OpenAI providers.
        gemini_client (InferenceClient | None): Client for Gemini providers.
        mistral_client (InferenceClient | None): Client for Mistral providers.
    """
    llamacpp_client: InferenceClient | None = None
    openai_client: InferenceClient | None = None
    gemini_client: InferenceClient | None = None
    mistral_client: InferenceClient | None = None

    def get_client(self, config: ModelConfig) -> InferenceClient:
        """Retrieves the appropriate inference client for the given model configuration.

        Args:
            config (ModelConfig): The configuration specifying the model host.

        Returns:
            InferenceClient: The registered client corresponding to the model host.

        Raises:
            ValueError: If no client is registered for the requested model host.
        """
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
        """Returns a list of all model hosts that currently have a registered client.

        Returns:
            list[ModelHost]: A list of model hosts with active clients.
        """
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
