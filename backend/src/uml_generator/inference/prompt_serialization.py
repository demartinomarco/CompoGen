from __future__ import annotations

from typing import Any

from uml_generator.domains.inference import PromptRequest


def prompt_request_as_dict(request: PromptRequest) -> dict[str, Any]:
    if request.messages is not None:
        return {
            "messages": [
                {
                    "role": message.role,
                    "content": message.content,
                }
                for message in request.messages
            ]
        }

    if request.prompt_text is not None:
        return {
            "messages": [
                {
                    "role": "user",
                    "content": request.prompt_text,
                }
            ]
        }

    raise ValueError("Invalid PromptRequest.")