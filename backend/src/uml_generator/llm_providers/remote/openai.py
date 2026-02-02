import logging
from typing import List, Optional

from openai import OpenAI as OpenAIClient
from openai.types.responses import ResponseInputItemParam, ResponseInputMessageContentListParam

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

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        contents, system_instruction = self._messages_to_contents(prompt)
        self.last_prompt = msgs_to_str(prompt)

        response = self.client.responses.create(
            model=self.model,
            instructions=system_instruction or None,
            input=contents,
            temperature=self.config.get("temperature"),
        )

        return response.output_text

    @staticmethod
    def _messages_to_contents(messages: List[Message]) -> tuple[List[ResponseInputItemParam], Optional[str]]:
        system_instruction: str = ""
        contents: List[ResponseInputItemParam] = []

        for m in messages:
            if m.role == "system":
                system_instruction = m.content
                continue
            content: ResponseInputMessageContentListParam = [{"type": "input_text", "text": m.content}]

            contents.append(
                {
                    "role": m.role,
                    "content": content,
                }
            )

        return contents, system_instruction
