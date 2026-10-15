from __future__ import annotations

"""Module for JSON serialization and deserialization of UML generator data."""

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


def json_default(value: Any) -> Any:
    """Custom JSON encoder for handling non-serializable types.

    Args:
        value: The object to serialize.

    Returns:
        A JSON-serializable representation of the value.

    Raises:
        TypeError: If the object type is not supported.
    """
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "value"):  # Enum
        return value.value
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def dump_json(path: Path, data: Any) -> None:
    """Saves data to a JSON file.

    Args:
        path: Path to the destination file.
        data: The data to be serialized.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=json_default),
        encoding="utf-8",
    )


def load_json(path: Path) -> dict[str, Any]:
    # print(f"Loading JSON from: {path}")
    """Loads data from a JSON file.

    Args:
        path: Path to the source file.

    Returns:
        The deserialized JSON data as a dictionary.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def timestamp_slug(dt: datetime | None = None) -> str:
    """Generates a filesystem-safe timestamp string.

    Args:
        dt: Optional datetime object. If None, current time is used.

    Returns:
        A string in the format YYYY-MM-DDTHH-MM-SS.
    """
    dt = dt or datetime.now()
    return dt.strftime("%Y-%m-%dT%H-%M-%S")


def to_jsonable(value: Any) -> Any:
    """Converts a complex object into a JSON-compatible Python object.

    Args:
        value: The object to convert.

    Returns:
        A version of the value that can be passed to json.dumps.
    """
    return json.loads(json.dumps(value, ensure_ascii=False, default=json_default))


def stable_json(value: Any) -> str:
    """Serializes an object to a JSON string with sorted keys for stability.

    Args:
        value: The object to serialize.

    Returns:
        A stable JSON string representation.
    """
    return json.dumps(to_jsonable(value), ensure_ascii=False, sort_keys=True)
