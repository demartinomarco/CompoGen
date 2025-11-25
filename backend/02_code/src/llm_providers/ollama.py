import json
import requests

from utils.chat_message import Message
from typing import List

from llm_providers.llm_query import LLMQuery


class OLLama(LLMQuery):
    def __init__(self):
        super().__init__()
        self.url = self.config.get('URL')
        print(self.url)
        self.model = self.config.get('MODEL')

    def send(self, prompt: List[Message], log: bool = False) -> str:
        data = {
            "model": self.model,
            "messages": [msg.to_dict() for msg in prompt]
        }
        output: str = ""
        with requests.post(self.url, json=data, stream=True) as r:
            for line in r.iter_lines():
                if not line:
                    continue
                event = json.loads(line.decode("utf-8"))
                if "message" in event:
                    output += event["message"]["content"]
                    if not log:
                        continue
                    print(event["message"]["content"], end="", flush=True)
        return output
