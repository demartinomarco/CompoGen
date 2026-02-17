import json
import logging
import os
import random
import shutil
import sys
import time
from pathlib import Path
from typing import List

from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import get_examples
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.llm_providers.remote.gemini import Gemini
from uml_generator.llm_providers.remote.mistral import MistralAI
from uml_generator.llm_providers.remote.openai import OpenAI
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import save_config, settings
from uml_generator.utils.logger import init_logger

logger = logging.getLogger(__name__)


def run_experiment():
    run_type = settings.get("RUN.run_type", "experiments")
    dir_path, datetime = init_logger(run_type=run_type, log_filename="uml_gen.log")

    prompts_ids = settings.get("LLM.inference")
    prompts = get_examples(prompts_ids)

    logger.info(f"Saving config in {dir_path}/experiment_config.toml")
    save_config(dir_path / "experiment_config.toml")

    logger.info(f"Copying config folder to {dir_path}/configs")
    shutil.copytree(Path("./resources/configs"), dir_path / "configs")

    llm = initialize_llm()

    data = {"schema_version": "1.0", "generation": []}

    start = time.perf_counter()

    for i, prompt in enumerate(prompts):
        trace_message = prompt[0]
        prompt_id = prompts_ids[i]

        try:
            few_shot_messages = get_few_shot_messages(trace_message)

            logger.info(
                "Generating diagram for prompt %s (%s/%s)",
                prompt_id,
                i + 1,
                len(prompts_ids),
            )

            messages = few_shot_messages + [trace_message]
            # Only add system prompt if running remote models, of if llama_cpp is running in chat mode
            if llm.use_system_prompt and (
                settings.get("LLM.model_host") != "llama_cpp"
                or settings.get("LLM.LLamaCPPModel.mode") == "chat"
            ):
                messages = [llm.system_message] + messages

            generated_diagram = llm.send(messages)
            result = {
                "experiment_id": f"{datetime}/{prompt_id}",
                "generation_time": f"{llm.last_exec_time}",
            }
            data["generation"].append(result)

            logger.info("Saving generated diagram to file")
            save_diagram_and_prompt_to_file(generated_diagram, dir_path, prompt_id, llm)
        except Exception:
            # Mostly remote models are the ones to throw exceptions.
            # In this case, terminate immediately to avoid causing high API cost
            logger.exception("Failed processing prompt_id=%s (index=%d)", prompt_id, i)
            sys.exit(1)

    data["total_generation_time"] = time.perf_counter() - start
    logger.info(f"Saving experiments metadata to {dir_path}/experiment_results.json")
    with open(dir_path / "experiment_results.json", "x") as f:
        json.dump(data, f, indent=2)


def save_diagram_and_prompt_to_file(
    generated_diagram: str, dir_path: Path, prompt_id: int, llm: LLMQuery
):
    os.makedirs(dir_path / str(prompt_id), exist_ok=True)
    if llm.last_prompt is not None:
        with open(
            dir_path / str(prompt_id) / "prompt.txt",
            "x",
            encoding="utf-8",
            newline="\n",
        ) as f:
            f.write(llm.last_prompt)
    with open(dir_path / str(prompt_id) / "component_diagram.txt", "x") as f:
        f.write(generated_diagram)


few_shot_examples = get_examples(settings.get("FewShot.examples_pool"))


def get_few_shot_messages(to_be_excluded: Message) -> list[Message]:
    # to_be_excluded is the prompt message, so the first element of the tuple
    examples: list[tuple[Message, Message]] = [
        ex for ex in few_shot_examples if ex[0].content != to_be_excluded.content
    ]

    if settings.get("FewShot.mode") == "random":
        logger.info("Loading few-shot examples in random mode")
        seed = settings.get("seed", 23)
        examples_number = settings.get("FewShot.num_examples")
        if examples_number > len(examples):
            logger.error(
                f"Requested {examples_number} few-shot examples, but only {len(examples)} available."
            )
            raise ValueError(
                f"Requested {examples_number} few-shot examples, but only {len(examples)} available."
            )

        rng = random.Random(seed)
        few_shot_pairs: list[tuple[Message, Message]] = rng.sample(
            examples, k=examples_number
        )
    elif settings.get("FewShot.mode") == "fixed":
        logger.info("Loading few-shot examples in fixed mode")
        few_shot_pairs: list[tuple[Message, Message]] = get_examples(
            settings.get("FewShot.examples")
        )
    else:
        logger.error(f"Unsupported few-shot mode: {settings.get('FewShot.mode')}")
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
    elif model_host == "gemini":
        llm = Gemini()
    elif model_host == "openai":
        llm = OpenAI()
    elif model_host == "mistralai":
        llm = MistralAI()
    else:
        raise ValueError(f"Unsupported model host: {model_host}")
    return llm
