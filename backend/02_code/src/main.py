from llm_providers.ollama import OLLama
from utils.chat_message import Message

llm = OLLama()
message = Message.user("Hi, what day is it?")
response = llm.send([message])
