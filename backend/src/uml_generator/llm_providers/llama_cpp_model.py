import logging
from typing import List

from jinja2 import Template
from llama_cpp import Llama
from llama_cpp.llama import LlamaGrammar

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings


class LlamaCppModel(LLMQuery):
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.logger.info("Initializing llama-cpp")
        super().__init__()

        model_path = self.config.get("model_path")
        n_ctx = self.config.get("n_ctx", 2048)
        n_threads = self.config.get("n_threads", 8)
        use_cpu = self.config.get("cpu", False)
        with open(
            self.config.get("text_completion_messages_template_file"),
            "r",
            encoding="utf-8",
        ) as f:
            self.completion_template = Template(f.read())

        self.use_grammar = self.config.get("grammar_constrained_generation", False)
        if self.use_grammar:
            self.grammar = LlamaGrammar.from_file(self.config.get("grammar_file"))

        if not model_path:
            self.logger.info("LLM config must include `model_path` pointing to a local GGUF file")
            raise ValueError("LLM config must include `model_path` pointing to a local GGUF file")

        self.llm = Llama(
            model_path=model_path,
            n_ctx=n_ctx,
            n_threads=n_threads,
            n_gpu_layers=0 if use_cpu else -1,
            verbose=False,
            seed=settings.get("seed", 23),
            repeat_penalty=self.config.get("repeat_penalty", 1.15),
            repeat_last_n=self.config.get("repeat_last_n", 256),
            top_k=self.config.get("top_k", 1),
        )

    def send(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        mode = self.config.get("mode", "chat")
        stop = self.config.get("stop", None)

        if mode == "chat":
            messages = [m.to_dict() for m in prompt]
            if len(messages) == 0:
                messages.append(Message.system(self.completion_template.render(experiment=experiment)))
            response = self.llm.create_chat_completion(
                messages=messages,
                max_tokens=self.config.get("max_new_tokens", 512),
                temperature=self.config.get("temperature", 0.2),
                grammar=self.grammar if self.use_grammar else None,
                stop=stop,
            )
            output = response["choices"][0]["message"]["content"]
        elif mode == "completion":
            chat_dicts = [m.to_dict() for m in prompt]
            rendered = self.completion_template.render(messages=chat_dicts, experiment=experiment)
            self.logger.info("Rendered completion prompt, length: %d", len(rendered))
            res = self.llm(
                rendered,
                max_tokens=self.config.get("max_new_tokens", 512),
                temperature=self.config.get("temperature", 0.2),
                stop=stop,
                grammar=self.grammar if self.use_grammar else None,
                echo=False,
            )
            output = res["choices"][0]["text"]

        if stop:
            if isinstance(stop, (list, tuple)):
                output += stop[0]
            else:
                output += stop

        return output
