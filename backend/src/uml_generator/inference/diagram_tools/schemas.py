from __future__ import annotations

from typing import Any


def diagram_input_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "diagram": {
                "type": "string",
                "description": "The candidate PlantUML component diagram to check.",
            }
        },
        "required": ["diagram"],
        "additionalProperties": False,
    }


def extract_diagram_argument(arguments: dict[str, Any]) -> str:
    diagram = arguments.get("diagram")

    if not isinstance(diagram, str):
        raise ValueError("Tool argument 'diagram' must be a string.")

    return diagram
