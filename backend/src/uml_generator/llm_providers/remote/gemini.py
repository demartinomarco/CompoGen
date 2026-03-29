import logging
from enum import Enum
from typing import List, Optional

from google import genai
from google.genai import types

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message, msgs_to_str


class BoolEnum(str, Enum):
    TRUE = "True"
    FALSE = "False"


class Gemini(LLMQuery):
    def __init__(self):
        super().__init__()
        self.logger = logging.getLogger(__name__)
        self.logger.info("Initializing Gemini client")
        self.client = genai.Client(api_key=self.config.get("api_key"))
        self.model = self.config.get("model")

    def _send_raw(
    self,
        prompt: str,
    ) -> str:
        raise NotImplementedError("Gemini does not support raw string prompts. Use a list of Message objects instead.")

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        contents = self._messages_to_contents(prompt)
        self.last_prompt = msgs_to_str(prompt)

        response = self.client.models.generate_content(
            model=self.model,
            config=types.GenerateContentConfig(
                temperature=self.config.get("temperature"),
                top_k=self.config.get("top_k"),
                system_instruction=self.system_message.content if self.use_system_prompt else None,
                max_output_tokens=self.config.get("max_new_tokens"),
                response_mime_type="text/x.enum",
                # response_schema=BoolEnum,
            ),
            contents=contents,
        )

        return response.text

    @staticmethod
    def _messages_to_contents(messages: List[Message]) -> List[types.Content]:
        contents: list[types.Content] = []

        for m in messages:
            role = "user" if m.role == "user" else "model"  # assistant -> model
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=m.content)]))

        return contents
