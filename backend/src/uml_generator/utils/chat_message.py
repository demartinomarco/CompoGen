import re
from typing import Literal

from pydantic import BaseModel, Field

RoleType = Literal["user", "system", "assistant"]

_TAG_RE = re.compile(
    r"<(?P<role>system|user|assistant)>\s*(?P<content>.*?)\s*</(?P=role)>",
    flags=re.DOTALL | re.IGNORECASE,
)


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

    @staticmethod
    def parse_rendered_template(text: str) -> list["Message"]:
        """
        Parse a rendered template containing <system>...</system>, <user>...</user>,
        <assistant>...</assistant> blocks into an ordered list of Messages.

        - Preserves ordering as it appears in the text.
        - Keeps code fences and markdown intact.
        - Strips only outer whitespace for each block.
        """
        messages: list[Message] = []
        for m in _TAG_RE.finditer(text):
            role = m.group("role").lower()
            content = m.group("content").strip()
            if not content:
                # Skip empty blocks defensively (even though Message enforces min_length=1)
                continue
            messages.append(Message(role=role, content=content))
        return messages

    def to_str(self):
        return f"{self.role}: {self.content}"

    def to_dict(self) -> dict[str, str]:
        """Convert Message object to regular dictionary with two strings"""
        return {"role": self.role, "content": self.content}


def msg_to_dict(messages: list[Message]) -> list[dict[str, str]]:
    return [msg.to_dict() for msg in messages]


def msgs_to_str(messages: list[Message]):
    return "\n".join(message.to_str() for message in messages)
