from llama_cpp import Llama
from typing import List
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message


class LlamaCppModel(LLMQuery):
    def __init__(self):
        super().__init__()

        model_path = self.config.get("model_path")
        n_ctx = self.config.get("n_ctx", 2048)
        n_threads = self.config.get("n_threads", 8)
        use_cpu = self.config.get("cpu", False)

        if not model_path:
            raise ValueError("LLM config must include `model_path` pointing to a local GGUF file")

        self.llm = Llama(
            model_path=model_path,
            n_ctx=n_ctx,
            n_threads=n_threads,
            n_gpu_layers=0 if use_cpu else -1,
            verbose=False,
        )

    def send(self, prompt: List[Message], log: bool = False) -> str:
        messages = [msg.to_dict() for msg in prompt]

        response = self.llm.create_chat_completion(
            messages=messages,
            max_tokens=self.config.get("max_new_tokens", 512),
            temperature=self.config.get("temperature", 0.2),
            stop=self.config.get("stop", None),
        )

        output = response["choices"][0]["message"]["content"]

        if log:
            print(output)

        return output
