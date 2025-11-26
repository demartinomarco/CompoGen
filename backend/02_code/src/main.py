from llm_providers.local_model import LocalModel
from utils.chat_message import Message

llm = LocalModel()
message = Message.user("Hi, what day is it?")
response = llm.send([message], log=True)
