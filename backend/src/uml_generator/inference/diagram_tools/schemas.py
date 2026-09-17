from __future__ import annotations

"""Schemas and utility functions for diagram tool arguments.

This module provides the JSON schema for validating tool inputs and helper
functions to extract specific arguments from the input dictionary.
"""

from typing import Any


def diagram_input_schema() -> dict[str, Any]:
    """Returns the JSON schema for the diagram input.

    Returns:
        dict[str, Any]: A dictionary representing the JSON schema for validating
            the input arguments for the diagram tool.
    """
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
    """Extracts and validates the 'diagram' argument from the provided arguments.

    Args:
        arguments (dict[str, Any]): The dictionary of arguments passed to the tool.

    Returns:
        str: The extracted diagram string.

    Raises:
        ValueError: If the 'diagram' argument is missing or not a string.
    """
    diagram = arguments.get("diagram")

    if not isinstance(diagram, str):
        raise ValueError("Tool argument 'diagram' must be a string.")

    return diagram
