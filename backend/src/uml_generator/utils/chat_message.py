from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, Template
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

    @staticmethod
    def parse_rendered_template(text: str) -> list["Message"]:
        """Parse a rendered messages template into an ordered list of Messages."""
        s = text.strip()
        if not s:
            return []

        decoder = json.JSONDecoder()
        idx = 0
        n = len(s)
        messages: list[Message] = []

        while idx < n:
            while idx < n and s[idx].isspace():
                idx += 1
            if idx >= n:
                break

            obj, next_idx = decoder.raw_decode(s, idx)
            idx = next_idx

            if not isinstance(obj, dict):
                continue

            role = str(obj.get("role", "")).lower().strip()
            if role not in {"system", "user", "assistant"}:
                continue

            content = obj.get("content", "")
            if not isinstance(content, str):
                content = str(content)
            content = content.strip()
            if not content:
                continue

            messages.append(Message(role=role, content=content))

        return messages

    @staticmethod
    def render_from_jinja(template_path: str | Path, **context: Any) -> list["Message"]:
        """Render a Jinja2 template file and parse it into Messages."""
        with open(
            template_path,
            "r",
            encoding="utf-8",
        ) as f:
            rendered_template = Template(f.read()).render(**context)
        return Message.parse_rendered_template(rendered_template)

    def to_str(self) -> str:
        return f"{self.role}: {self.content}"

    def to_dict(self) -> dict[str, str]:
        """Convert Message object to regular dictionary with two strings"""
        return {"role": self.role, "content": self.content}


def msg_to_dict(messages: list[Message]) -> list[dict[str, str]]:
    return [msg.to_dict() for msg in messages]


def msgs_to_str(messages: list[Message]) -> str:
    return "\n".join(message.to_str() for message in messages)
