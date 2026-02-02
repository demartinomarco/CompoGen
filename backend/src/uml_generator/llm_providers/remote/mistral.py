import logging
from typing import List

from mistralai import Mistral

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message, msgs_to_str


class MistralAI(LLMQuery):
    def __init__(self):
        super().__init__()
        self.logger = logging.getLogger(__name__)
        self.logger.info("Initializing Mistral client")
        self.client = Mistral(api_key=self.config.get("api_key"))
        self.model = self.config.get("model")

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        if self.use_system_prompt:
            prompt = [self.system_message] + prompt
        chat_dicts = [m.to_dict() for m in prompt]
        stop = self.config.get("stop")
        self.last_prompt = msgs_to_str(prompt)

        response = self.client.chat.complete(
            model=self.model,
            temperature=self.config.get("temperature"),
            messages=chat_dicts,
            stop=stop,
        )

        output = response.choices[0].message.content
        if stop:
            if isinstance(stop, (list, tuple)):
                output += stop[0]
            else:
                output += stop
        return output
