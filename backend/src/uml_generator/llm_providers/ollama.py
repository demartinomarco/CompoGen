import json
from typing import List

import requests

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message


class OLLama(LLMQuery):
    def __init__(self):
        super().__init__()
        self.url = self.config.get("URL")
        self.model = self.config.get("MODEL")

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        data = {"model": self.model, "messages": [msg.to_dict() for msg in prompt]}
        output: str = ""
        with requests.post(self.url, json=data, stream=True) as r:
            for line in r.iter_lines():
                if not line:
                    continue
                event = json.loads(line.decode("utf-8"))
                if "message" in event:
                    output += event["message"]["content"]
        return output
