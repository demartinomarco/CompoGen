from __future__ import annotations

import ctypes
from typing import Any, List

from jinja2 import Template
from llama_cpp import (
    Llama,
    llama_cpp,
)
from llama_cpp.llama import LlamaGrammar

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings


class LlamaCppModel(LLMQuery):
    def __init__(self):
        super().__init__()
        self.logger.info("Initializing llama-cpp")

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
            self.grammar = LlamaGrammar.from_file(self.grammar_file_path)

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

    def _send_raw(
        self,
        prompt: str,
    ) -> str:
        res = self.llm(
            prompt,
            max_tokens=self.config.get("max_new_tokens", 512),
            temperature=self.config.get("temperature", 0.2),
            grammar=self.grammar if self.use_grammar else None,
            echo=False,
        )
        self.last_prompt = prompt
        return res["choices"][0]["text"]

    def _send_impl(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
    ) -> str:
        mode = self.config.get("mode", "chat")
        stop = self.config.get("stop", None)

        if mode == "chat":
            if self.use_system_prompt:
                prompt = [self.system_message] + prompt
            messages = [m.to_dict() for m in prompt]

            self.last_prompt = format_prompt_like_llamacpp(self.llm, messages)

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
            rendered = self.completion_template.render(messages=chat_dicts, experiment=experiment, grammar=self.grammar_text)
            self.last_prompt = rendered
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


def format_prompt_like_llamacpp(llm, messages: list[dict[str, Any]], add_generation_prompt: bool = True) -> str:
    """
    Returns the exact prompt string after llama.cpp applies the model's chat template.

    - llm: your llama_cpp.Llama instance
    - messages: OpenAI-style [{"role": "...", "content": "..."}]
    - add_generation_prompt: whether to end with assistant prefix/token(s)
    """

    # 1) Get the template stored in the GGUF metadata
    tmpl = llm.metadata.get("tokenizer.chat_template")
    if not tmpl:
        raise RuntimeError("Model metadata has no tokenizer.chat_template; cannot apply model-specific template.")

    # llama_chat_apply_template expects bytes (char*)
    tmpl_b = tmpl.encode("utf-8")

    # 2) Build llama_chat_message[] (ctypes) from messages
    ChatMsg = llama_cpp.llama_chat_message  # struct { const char * role; const char * content; }

    chat_arr = (ChatMsg * len(messages))()
    # keep references alive so their buffers don't get GC'd
    keepalive: list[bytes] = []

    for i, m in enumerate(messages):
        role_b = str(m["role"]).encode("utf-8")
        content_b = str(m.get("content", "")).encode("utf-8")
        keepalive.extend([role_b, content_b])

        chat_arr[i].role = ctypes.c_char_p(role_b)
        chat_arr[i].content = ctypes.c_char_p(content_b)

    # 3) Two-pass call: first get required buffer size, then render into buffer
    # API docs: returns bytes written or bytes needed if buffer too small :contentReference[oaicite:1]{index=1}
    needed = llama_cpp.llama_chat_apply_template(
        tmpl_b,
        chat_arr,
        len(messages),
        bool(add_generation_prompt),
        None,  # no buffer => ask for required size
        0,
    )
    if needed < 0:
        raise RuntimeError(f"llama_chat_apply_template failed (needed={needed})")

    buf = ctypes.create_string_buffer(needed)
    written = llama_cpp.llama_chat_apply_template(
        tmpl_b,
        chat_arr,
        len(messages),
        bool(add_generation_prompt),
        buf,
        needed,
    )
    if written < 0:
        raise RuntimeError(f"llama_chat_apply_template failed (written={written})")

    return buf.raw[:written].decode("utf-8", errors="replace")
