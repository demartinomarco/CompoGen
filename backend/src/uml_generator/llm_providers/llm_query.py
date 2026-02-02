import logging
import time
from abc import ABC, abstractmethod
from typing import List

from uml_generator.core.data_loader import Experiment
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings


class LLMQuery(ABC):
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.config = settings.get(f"LLM.{self.__class__.__name__.upper()}", {})
        self.last_prompt = None
        self.grammar_file_path = settings.get("LLM.grammar_file")
        self.grammar_in_prompt = settings.get("LLM.grammar_in_prompt")
        with open(self.grammar_file_path, "r", encoding="utf-8") as f:
            self.grammar_text = f.read()

    def send(
        self,
        prompt: List[Message],
        experiment: "Experiment | None" = None,
    ) -> str:
        start = time.perf_counter()

        try:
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
