from typing import List

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

from uml_generator.core.data_loader import Experiment
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message


class LocalModel(LLMQuery):
    def __init__(self):
        super().__init__()
        self.hf_token = self.config.get("HF_TOKEN")
        self.use_cpu = self.config.get("cpu", False)

        self.tokeniser_configs = {"token": self.hf_token}

        common_configs = {
            "token": self.hf_token,
        }

        if self.use_cpu:
            # CPU configuration
            self.model_configs = {
                **common_configs,
                "dtype": torch.float32,
                "device_map": "cpu",
                "low_cpu_mem_usage": True,
            }
        else:
            # GPU configuration with quantization
            self.model_configs = {
                **common_configs,
                "dtype": torch.bfloat16,
                "device_map": "cuda",
                "quantization_config": BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=torch.bfloat16,
                ),
            }

        self.model = AutoModelForCausalLM.from_pretrained(
            self.config.get("model"), **self.model_configs
        )
        self.tokeniser = AutoTokenizer.from_pretrained(
            self.config.get("model"), **self.tokeniser_configs
        )

        if self.tokeniser.pad_token is None:
            self.tokeniser.pad_token = self.tokeniser.eos_token

    def send(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
        log: bool = False,
    ) -> str:
        messages = [msg.to_dict() for msg in prompt]

        encoded = self.tokeniser.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_tensors="pt"
        )

        device = "cpu" if self.use_cpu else "cuda"
        input_ids = encoded.to(device)

        attention_mask = (input_ids != self.tokeniser.pad_token_id).int().to(device)
        output_ids = self.model.generate(
            input_ids,
            attention_mask=attention_mask,
            pad_token_id=self.tokeniser.pad_token_id,
            eos_token_id=self.tokeniser.eos_token_id,
            max_new_tokens=512,
        )

        output = self.tokeniser.decode(
            output_ids[0, input_ids.size(1) :], skip_special_tokens=True
        )

        if log:
            print(output)

        return output
