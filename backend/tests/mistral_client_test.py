"""MistralClient must surface the real error and not retry errors that retrying cannot fix."""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

# stand-in for the mistralai package, so the test needs neither the SDK nor an API key
sys.modules.setdefault("mistralai", types.SimpleNamespace(Mistral=lambda api_key: None))

from uml_generator.domains.inference import PromptRequest  # noqa: E402
from uml_generator.domains.models import MistralParams, ModelConfig, ModelHost, PromptFormat, TaskType  # noqa: E402
from uml_generator.inference.clients import mistral_client  # noqa: E402


class APIError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def reply(text: str):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text))])


CONFIG = ModelConfig(
    task_type=TaskType.GENERATION, prompt_format=PromptFormat.CHAT, model_host=ModelHost.MISTRAL,
    model="mistral-large-2512", few_shot_k=0, grammar_prompting=False, dataset_item="x", seed=21,
    mistral=MistralParams(temperature=0.0),
)


class TestMistralClientErrors(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"MISTRAL_API_KEY": "test"})
        env.start()
        self.addCleanup(env.stop)
        sleep = mock.patch.object(mistral_client.time, "sleep")  # no real backoff waits
        sleep.start()
        self.addCleanup(sleep.stop)
        self.client = mistral_client.MistralClient(max_attempts=4)
        self.complete = mock.Mock()
        self.client._client = types.SimpleNamespace(chat=types.SimpleNamespace(complete=self.complete))

    def generate(self):
        return self.client.generate(CONFIG, PromptRequest(prompt_text="spec"))

    def test_permanent_error_fails_immediately_with_the_real_message(self):
        self.complete.side_effect = APIError(401, "Unauthorized: invalid API key")
        with self.assertRaisesRegex(RuntimeError, "invalid API key"):
            self.generate()
        self.assertEqual(self.complete.call_count, 1)

    def test_temporary_errors_are_retried(self):
        self.complete.side_effect = [APIError(503, "Service unavailable"), ConnectionError("reset"), reply("ok")]
        self.assertEqual(self.generate().text, "ok")
        self.assertEqual(self.complete.call_count, 3)

    def test_last_error_is_reported_when_retries_run_out(self):
        self.complete.side_effect = APIError(502, "Bad gateway")
        with self.assertRaisesRegex(RuntimeError, "Bad gateway"):
            self.generate()
        self.assertEqual(self.complete.call_count, 4)


if __name__ == "__main__":
    unittest.main()
