import logging
import time
from abc import ABC, abstractmethod
from typing import List

from jinja2 import Template

from uml_generator.core.data_loader import Experiment
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings


class LLMQuery(ABC):
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.config = settings.get(f"LLM.{self.__class__.__name__.upper()}", {})
        self.last_prompt = None

        self.grammar_in_prompt = settings.get("LLM.grammar_in_prompt")
        self.grammar_text = None
        self.grammar_file_path = settings.get("LLM.grammar_file")
        if self.grammar_in_prompt:
            with open(self.grammar_file_path, "r", encoding="utf-8") as f:
                self.grammar_text = f.read()

        self.use_system_prompt = settings.get("LLM.use_system_prompt")
        with open(settings.get("LLM.system_prompt_file"), "r", encoding="utf-8") as f:
            system_prompt_template = Template(f.read())
            if self.grammar_in_prompt:
                self.system_message = Message.system(system_prompt_template.render(grammar=self.grammar_text))
            else:
                self.system_message = Message.system(system_prompt_template.render())
                
    def set_system_message(self, system_message: str):
        if not system_message.strip():
            return
        self.use_system_prompt = True
        self.system_message = Message.system(system_message)

    def send(
        self,
        prompt: List[Message],
        experiment: "Experiment | None" = None,
        raw_text: str | None = None,
    ) -> str:
        start = time.perf_counter()

        try:
            if raw_text:
                result = self._send_raw(raw_text)
            else:
                result = self._send_impl(prompt, experiment)
            return result
        finally:
            self.last_exec_time = time.perf_counter() - start
            self.logger.info(
                "Query to LLM executed in %.3f seconds",
                self.last_exec_time,
            )

    @abstractmethod
    def _send_impl(
        self,
        prompt: List[Message],
        experiment: "Experiment | None" = None,
    ) -> str:
        pass

    @abstractmethod
    def _send_raw(
        self,
        prompt: str,
    ) -> str:
        pass
