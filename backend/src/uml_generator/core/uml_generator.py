import os
from datetime import datetime

from uml_generator import OLLama, LocalModel
from uml_generator.core.data_loader import get_examples
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings


def run_experiment():
    llm: LLMQuery
    model_host = settings.get('LLM.model_host')
    if model_host == 'ollama': llm = OLLama()
    elif  model_host == 'local': llm = LocalModel()
    elif model_host == 'llama_cpp': llm = LlamaCppModel()
    else: raise ValueError(f"Unsupported model host: {model_host}")

    # flatten list[tuple[Message, Message]] to  list[Message, Message]
    few_shot: list[Message] = [
        message
        for example in get_examples(settings.get('FewShot.examples'))
        for message in example
    ]
    prompts_id = settings.get('LLM.inference')
    prompts = get_examples(prompts_id)

    run_start = datetime.now().astimezone().isoformat()

    for i, prompt in enumerate(prompts):
        trace = prompt[0]
        generated_diagram = llm.send(few_shot + [trace], log=settings.get('LLM.log'))
        dir_path = f'./experiments/{run_start}/{prompts_id[i]}/'
        os.makedirs(dir_path, exist_ok=True)
        with open(f'{dir_path}/component_diagram.txt', 'x') as f:
            f.write(generated_diagram)