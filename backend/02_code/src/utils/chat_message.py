from pydantic import BaseModel, Field
from typing import Literal

RoleType = Literal["user", "system", "assistant"]


class Message(BaseModel):
    role: RoleType
    content: str = Field(..., min_length=1)

    @classmethod
    def user(cls, content: str) -> "Message":
        return cls(role="user", content=content)

    @classmethod
    def assistant(cls, content: str) -> "Message":
        return cls(role="assistant", content=content)

    @classmethod
    def system(cls, content: str) -> "Message":
        return cls(role="system", content=content)

    def print(self):
        nl = "\n"
        nlt = "\n    "
        print(f"{self.role.capitalize()}: {self.content.replace(nl, nlt)}")

    def to_dict(self) -> dict[str, str]:
        """Convert Message object to regular dictionary with two strings"""
        return {"role": self.role, "content": self.content}


def msg_to_dict(messages: list[Message]) -> list[dict[str, str]]:
    return [msg.to_dict() for msg in messages]


def print_chat(messages: list[Message]):
    for message in messages:
        message.print()
