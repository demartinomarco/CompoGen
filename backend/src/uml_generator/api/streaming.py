from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Any, Iterator

from uml_generator.domains.inference import GenerationStreamEvent
from uml_generator.inference.streaming import done_event


def encode_ndjson_event(event: GenerationStreamEvent) -> str:
    return json.dumps(_jsonable(event), ensure_ascii=False) + "\n"


def error_event(exc: Exception) -> GenerationStreamEvent:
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
    try:
        for event in events:
            yield encode_ndjson_event(event)
    except Exception as exc:
        yield encode_ndjson_event(error_event(exc))
    finally:
        yield encode_ndjson_event(done_event())


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value

    if is_dataclass(value):
        return _jsonable(asdict(value))

    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]

    return value
