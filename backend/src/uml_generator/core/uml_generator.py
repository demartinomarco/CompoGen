import os
import random
from datetime import datetime

from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import get_examples
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings, save_config


def run_experiment():
    llm = initialize_llm()

    few_shot_messages = get_few_shot_messages()

    prompts_ids = settings.get("LLM.inference")
    prompts = get_examples(prompts_ids)

    run_start = datetime.now().astimezone().isoformat()
    dir_path = f"./experiments/{run_start}/"
    os.makedirs(dir_path, exist_ok=True)
    save_config(dir_path + "experiment_config.toml")

    for i, prompt in enumerate(prompts):
        trace_message = prompt[0]
        generated_diagram = llm.send(
            few_shot_messages + [trace_message], log=settings.get("LLM.log")
        )
        save_diagram_to_file(generated_diagram, dir_path, prompts_ids[i])


def save_diagram_to_file(generated_diagram: str, dir_path: str, prompt_id: int):
    os.makedirs(f"{dir_path}/{prompt_id}", exist_ok=True)
    with open(f"{dir_path}/{prompt_id}/component_diagram.txt", "x") as f:
        f.write(generated_diagram)


def get_few_shot_messages() -> list[Message]:
    examples: list[tuple[Message, Message]] = get_examples(
        settings.get("FewShot.examples_pool")
    )
    if settings.get("FewShot.mode") == "random":
        seed = settings.get("FewShot.seed")
        examples_number = settings.get("FewShot.num_examples")
        if examples_number > len(examples):
            raise ValueError(
                f"Requested {examples_number} few-shot examples, but only {len(examples)} available."
            )

        rng = random.Random(seed)
        few_shot_pairs: list[tuple[Message, Message]] = rng.sample(
            examples, k=examples_number
        )
    elif settings.get("FewShot.mode") == "fixed":
        few_shot_pairs: list[tuple[Message, Message]] = get_examples(
            settings.get("FewShot.examples")
        )
    else:
        raise ValueError(f"Unsupported few-shot mode: {settings.get('FewShot.mode')}")

    # flatten list[tuple[Message, Message]] to  list[Message, Message]
    few_shot_messages: list[Message] = [
        message for example in few_shot_pairs for message in example
    ]
    return few_shot_messages


def initialize_llm() -> LLMQuery:
    llm: LLMQuery
    model_host = settings.get("LLM.model_host")
    if model_host == "ollama":
        llm = OLLama()
    elif model_host == "local":
        llm = LocalModel()
    elif model_host == "llama_cpp":
        llm = LlamaCppModel()
    else:
        raise ValueError(f"Unsupported model host: {model_host}")
    return llm
