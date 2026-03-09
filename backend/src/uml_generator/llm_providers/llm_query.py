import logging
import random
import time
from abc import ABC, abstractmethod
from typing import List, Optional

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
        raw_text: str | None = None,
        experiment: "Experiment | None" = None,
    ) -> str:
        start = time.perf_counter()

        if raw_text is not None:
            return self._send_raw(prompt=raw_text)

        max_retries = 5
        base_delay = 1.0
        max_delay = 60.0

        attempt = 0
        while True:
            try:
                result = self._send_impl(prompt, experiment)
                return result
            except Exception as e:
                retry_after = self._extract_retry_after_seconds(e)
                retryable = self._is_retryable_error(e)

                if (not retryable) or attempt >= max_retries:
                    raise

                if retry_after is None:
                    # exponential backoff with small jitter
                    delay = min(max_delay, base_delay * (2**attempt))
                    delay *= random.uniform(0.9, 1.1)
                else:
                    delay = min(max_delay, retry_after)

                attempt += 1
                self.logger.warning(
                    "Retryable LLM error on attempt %d/%d: %r. Sleeping %.2f seconds before retry.",
                    attempt,
                    max_retries,
                    e,
                    delay,
                )
                time.sleep(delay)
            finally:
                self.last_exec_time = time.perf_counter() - start
                self.logger.warning(
                    "Query to LLM executed in %.3f seconds",
                    self.last_exec_time,
                )

    def _is_retryable_error(self, e: Exception) -> bool:
        status_code = getattr(e, "status_code", None)

        # Some SDKs wrap an HTTP response object
        response = getattr(e, "response", None)
        if status_code is None and response is not None:
            status_code = getattr(response, "status_code", None)

        if status_code == 429:
            return True
        if isinstance(status_code, int) and 500 <= status_code < 600:
            return True

        msg = str(e).lower()
        retry_markers = [
            "rate limit",
            "too many requests",
            "retry after",
            "temporarily unavailable",
            "timeout",
            "timed out",
            "connection reset",
        ]
        return any(marker in msg for marker in retry_markers)

    def _extract_retry_after_seconds(self, e: Exception) -> Optional[float]:
        response = getattr(e, "response", None)
        headers = getattr(response, "headers", None)

        if headers:
            value = headers.get("retry-after") or headers.get("Retry-After")
            if value:
                try:
                    return max(0.0, float(value))
                except ValueError:
                    pass

        # fallback: parse textual hints like "try again in 665ms" / "2.5s"
        msg = str(e).lower()

        import re

        m = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*ms", msg)
        if m:
            return float(m.group(1)) / 1000.0

        m = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*s", msg)
        if m:
            return float(m.group(1))

        return None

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
