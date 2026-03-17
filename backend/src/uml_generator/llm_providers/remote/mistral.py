import logging
import random
import time
from threading import Lock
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

        self.min_request_interval = float(self.config.get("min_request_interval", 1.3))
        self.rate_limit_cooldown = float(self.config.get("rate_limit_cooldown", 8.0))
        self.rate_limit_cooldown_max = float(self.config.get("rate_limit_cooldown_max", 60.0))

        self._lock = Lock()
        self._last_request_started_at = 0.0
        self._next_allowed_at = 0.0
        self._cooldown = self.rate_limit_cooldown

    def _send_raw(
    self,
        prompt: str,
    ) -> str:
        raise NotImplementedError("Mistral does not support raw string prompts. Use a list of Message objects instead.")

    def _wait_for_slot(self) -> None:
        with self._lock:
            now = time.monotonic()
            allowed_at = max(
                self._next_allowed_at,
                self._last_request_started_at + self.min_request_interval,
            )
            sleep_for = max(0.0, allowed_at - now)

        if sleep_for > 0:
            self.logger.info("Throttling Mistral request for %.2fs", sleep_for)
            time.sleep(sleep_for)

        with self._lock:
            self._last_request_started_at = time.monotonic()

    def _register_rate_limit(self) -> float:
        with self._lock:
            jitter = random.uniform(0.9, 1.1)
            delay = min(self.rate_limit_cooldown_max, self._cooldown * jitter)
            self._next_allowed_at = max(self._next_allowed_at, time.monotonic() + delay)
            self._cooldown = min(self.rate_limit_cooldown_max, self._cooldown * 2.0)
            return delay

    def _register_success(self) -> None:
        with self._lock:
            self._cooldown = self.rate_limit_cooldown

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

        max_retries = int(self.config.get("max_retries", 5))

        for attempt in range(max_retries + 1):
            self._wait_for_slot()
            try:
                response = self.client.chat.complete(
                    model=self.model,
                    temperature=self.config.get("temperature"),
                    messages=chat_dicts,
                    stop=stop,
                    max_tokens=self.config.get("max_new_tokens"),
                )
                self._register_success()
                output = response.choices[0].message.content
                if stop:
                    if isinstance(stop, (list, tuple)):
                        output += stop[0]
                    else:
                        output += stop
                return output
            except Exception as e:
                status_code = getattr(e, "status_code", None)
                if status_code != 429 or attempt >= max_retries:
                    raise

                delay = self._register_rate_limit()
                self.logger.warning(
                    "Mistral 429 on attempt %d/%d, cooling down for %.2fs",
                    attempt + 1,
                    max_retries,
                    delay,
                )

        raise RuntimeError("Unreachable")
