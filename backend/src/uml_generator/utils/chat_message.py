from typing import Literal

from pydantic import BaseModel, Field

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

    def to_str(self):
        return f"{self.role}: {self.content}"

    def to_dict(self) -> dict[str, str]:
        """Convert Message object to regular dictionary with two strings"""
        return {"role": self.role, "content": self.content}


def msg_to_dict(messages: list[Message]) -> list[dict[str, str]]:
    return [msg.to_dict() for msg in messages]


def msgs_to_str(messages: list[Message]):
    return "\n".join(message.to_str() for message in messages)