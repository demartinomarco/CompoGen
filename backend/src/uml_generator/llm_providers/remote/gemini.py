import logging
from typing import List, Optional

from google import genai
from google.genai import types

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message, msgs_to_str


class Gemini(LLMQuery):
    def __init__(self):
        super().__init__()
        self.logger = logging.getLogger(__name__)
        self.logger.info("Initializing Gemini client")
        self.client = genai.Client(api_key=self.config.get("api_key"))
        self.model = self.config.get("model")

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        contents, system_instruction = self._messages_to_contents(prompt)
        self.last_prompt = msgs_to_str(prompt)

        response = self.client.models.generate_content(
            model=self.model,
            config=types.GenerateContentConfig(
                temperature=self.config.get("temperature"),
                top_k=self.config.get("top_k"),
                system_instruction=system_instruction,
            ),
            contents=contents,
        )
        
        return response.text

    @staticmethod
    def _messages_to_contents(messages: List[Message]) -> tuple[List[types.Content], Optional[str]]:
        system_instruction: str = ""
        contents: list[types.Content] = []

        for m in messages:
            if m.role == "system":
                system_instruction = m.content
                continue

            role = "user" if m.role == "user" else "model"  # assistant -> model
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=m.content)]))

        return contents, system_instruction
