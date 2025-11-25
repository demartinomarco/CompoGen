from llm_providers.ollama import OLLama
from utils.chat_message import Message
from utils.config import settings

print(settings.test)
assert settings.test == 345

llm = OLLama()
message = Message.user("Hi, what day is it?")
response = llm.send([message])
