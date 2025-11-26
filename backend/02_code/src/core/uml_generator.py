from core.data_loader import get_examples
from llm_providers.llm_query import LLMQuery
from llm_providers.local_model import LocalModel
from llm_providers.ollama import OLLama
from utils.chat_message import Message
from utils.config import settings

def run_experiment():
    llm: LLMQuery = OLLama() if settings.get('LLM.model_host') == 'ollama' else LocalModel()
    # flatten list[tuple[Message, Message]] to  list[Message, Message]
    few_shot: list[Message] = [
        message
        for example in get_examples(settings.get('FewShot.examples'))
        for message in example
    ]
    prompts = get_examples(settings.get('LLM.inference'))

    for prompt in prompts:
        trace = prompt[0]
        reference_diagram = prompt[1]
        llm.send(few_shot + [trace], log=settings.get('LLM.log'))