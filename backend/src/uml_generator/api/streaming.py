from __future__ import annotations

"""Utilities for streaming UML generation events as NDJSON.

This module provides functions to encode generation stream events into 
Newline Delimited JSON (NDJSON) format, handle streaming errors, and 
ensure that data structures are JSON-serializable.
"""

import json
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Any, Iterator

from uml_generator.domains.inference import GenerationStreamEvent
from uml_generator.inference.streaming import done_event


def encode_ndjson_event(event: GenerationStreamEvent) -> str:
    """Encodes a GenerationStreamEvent into a single NDJSON line.

    Args:
        event: The stream event to encode.

    Returns:
        A JSON string representation of the event followed by a newline.
    """
    return json.dumps(_jsonable(event), ensure_ascii=False) + "\n"


def error_event(exc: Exception) -> GenerationStreamEvent:
    """Creates a GenerationStreamEvent representing an error.

    Args:
        exc: The exception that occurred during generation.

    Returns:
        A GenerationStreamEvent of type 'error' containing the exception details.
    """
    return GenerationStreamEvent(
        type="error",
        data={
            "error_type": type(exc).__name__,
            "message": str(exc),
        },
    )


def encode_stream_with_errors(
    events: Iterator[GenerationStreamEvent],
) -> Iterator[str]:
    """Wraps an event stream to handle exceptions and ensure a completion event.

    Iterates through the provided events, encoding each to NDJSON. If an exception
    occurs, it yields an error event. Finally, it always yields a 'done' event.

    Args:
        events: An iterator of generation stream events.

    Yields:
        NDJSON encoded strings for each event, including potential error and 
        completion events.
    """
    try:
        for event in events:
            yield encode_ndjson_event(event)
    except Exception as exc:
        yield encode_ndjson_event(error_event(exc))
    finally:
        yield encode_ndjson_event(done_event())


def _jsonable(value: Any) -> Any:
    """Recursively converts a value into a JSON-serializable format.

    Handles Enums, dataclasses, dictionaries, and sequences by converting 
    them to their primitive JSON counterparts.

    Args:
        value: The value to make JSON-serializable.

    Returns:
        A JSON-serializable version of the input value.
    """
    if isinstance(value, Enum):
        return value.value

    if is_dataclass(value):
        return _jsonable(asdict(value))

    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]

    return value
