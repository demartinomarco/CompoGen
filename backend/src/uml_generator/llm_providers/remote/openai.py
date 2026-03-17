import logging
from typing import List, Optional

from openai import OpenAI as OpenAIClient
from openai.types.responses import (
    ResponseInputItemParam,
    ResponseInputMessageContentListParam,
)

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message, msgs_to_str


class OpenAI(LLMQuery):
    def __init__(self):
        super().__init__()
        self.logger = logging.getLogger(__name__)
        self.logger.info("Initializing OpenAI client")
        self.client = OpenAIClient(api_key=self.config.get("api_key"))
        self.model = self.config.get("model")

    def _send_raw(
        self,
        prompt: str,
    ) -> str:
        raise NotImplementedError("ChatGPT does not support raw string prompts. Use a list of Message objects instead.")

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        contents = self._messages_to_contents(prompt)
        self.last_prompt = msgs_to_str(prompt)

        response = self.client.responses.create(
            model=self.model,
            instructions=self.system_message.content if self.use_system_prompt else None,
            input=contents,
            temperature=self.config.get("temperature"),
            max_output_tokens=self.config.get("max_new_tokens"),
        )

        return response.output_text

    @staticmethod
    def _messages_to_contents(messages: List[Message]) -> List[ResponseInputItemParam]:
        contents: List[ResponseInputItemParam] = []

        for m in messages:
            if m.role == "system":
                continue

            if m.role == "user":
                content = [{"type": "input_text", "text": m.content}]
            elif m.role == "assistant":
                content = [{"type": "output_text", "text": m.content}]
            else:
                raise ValueError(f"Unsupported role: {m.role}")

            contents.append(
                {
                    "type": "message",
                    "role": m.role,
                    "content": content,
                }
            )

        return contents
