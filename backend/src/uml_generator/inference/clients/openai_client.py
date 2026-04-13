from __future__ import annotations

from uml_generator.domains.inference import PromptRequest
from uml_generator.domains.models import ModelConfig
from uml_generator.inference.clients.base import InferenceClient


class OpenAIClient(InferenceClient):
    """
    Expects an initialized OpenAI SDK client to be passed in.
    """

    def __init__(self, sdk_client) -> None:
        self._client = sdk_client

    def generate(self, config: ModelConfig, request: PromptRequest) -> str:
        if request.messages is None:
            raise ValueError("OpenAIClient currently supports only chat-style requests.")

        temperature = None
        if config.openai is not None:
            temperature = config.openai.temperature

        response = self._client.chat.completions.create(
            model=config.model,
            messages=[
                {"role": message.role, "content": message.content}
                for message in request.messages
            ],
            temperature=temperature,
        )
        content = response.choices[0].message.content
        return content if content is not None else ""