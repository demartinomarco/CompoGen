from __future__ import annotations

"""Provides functionality to manage and retrieve the catalog of available models and datasets."""

import json
from pathlib import Path
from typing import Any, Literal, TypedDict

from uml_generator.domains.models import ModelHost
from uml_generator.storage.dataset_store import DatasetStore


class AvailableModel(TypedDict):
    """Represents a model available in the catalog.

    Attributes:
        location: Whether the model is hosted 'remote' or 'local'.
        model_host: The host providing the model.
        group: The group the model belongs to.
        name: The display name of the model.
        model: The internal identifier of the model. For llama.cpp models it is the name
            sent to the llama-swap / llama-server endpoint.
        supports_system_prompt: Whether the chat template accepts a system message.
        supports_thinking: Whether the model has native thinking (CoT).
        supports_tools: Whether the model supports native tool calls (agentic mode).
        supports_gcd: Whether grammar-constrained decoding is available (llama.cpp only).
        prompt_formats: The usable prompt formats ("chat", "text").
        context_size: The context window in tokens.
        embedding: Whether this is an embedding model (not a generation model).
    """
    location: Literal["remote", "local"]
    model_host: str
    group: str
    name: str
    model: str
    supports_system_prompt: bool
    supports_thinking: bool
    supports_tools: bool
    supports_gcd: bool
    prompt_formats: list[str]
    context_size: int
    embedding: bool


class DatasetItemSummary(TypedDict):
    """A summary of a dataset item.

    Attributes:
        id: The unique identifier of the dataset item.
        group: The name of the dataset.
        name: The name of the item.
        specification: The specification text of the item.
        reference_diagram: The content of the first reference diagram, if available.
        diagram_count: The total number of diagrams associated with the item.
    """
    id: str
    group: str
    name: str
    specification: str
    reference_diagram: str
    diagram_count: int


MODELS_PATH = Path("./resources/models.json")
_MODEL_LOCATIONS = {"remote", "local"}
_MODEL_HOSTS = {host.value for host in ModelHost}
_PROMPT_FORMATS = {"chat", "text"}
_CAPABILITY_FLAGS = (
    "supports_system_prompt",
    "supports_thinking",
    "supports_tools",
    "supports_gcd",
    "embedding",
)


def load_model_catalog(path: Path = MODELS_PATH) -> list[AvailableModel]:
    """Loads every model of the catalog, generation and embedding models alike.

    Args:
        path: The path to the JSON file containing the model catalog.

    Returns:
        A list of AvailableModel dictionaries.

    Raises:
        ValueError: If the JSON content is not a list or if a model entry is invalid.
    """
    raw_models = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(raw_models, list):
        raise ValueError(f"Model catalog must be a JSON array: {path}")

    return [_parse_model(raw_model, path=path) for raw_model in raw_models]


def load_available_models(path: Path = MODELS_PATH) -> list[AvailableModel]:
    """Loads the generation models of the catalog (embedding models are left out).

    Args:
        path: The path to the JSON file containing the model catalog.

    Returns:
        A list of AvailableModel dictionaries.

    Raises:
        ValueError: If the JSON content is not a list or if a model entry is invalid.
    """
    return [model for model in load_model_catalog(path) if not model["embedding"]]


def load_embedding_models(path: Path = MODELS_PATH) -> list[AvailableModel]:
    """Loads the embedding models of the catalog.

    Args:
        path: The path to the JSON file containing the model catalog.

    Returns:
        A list of AvailableModel dictionaries.
    """
    return [model for model in load_model_catalog(path) if model["embedding"]]


def dataset_item_summaries(dataset_store: DatasetStore) -> list[DatasetItemSummary]:
    """Generates summaries for all items in the dataset store.

    Args:
        dataset_store: The store containing dataset items.

    Returns:
        A list of DatasetItemSummary dictionaries, sorted by item ID.
    """
    return [
        {
            "id": item_id,
            "group": item.dataset_name,
            "name": item.item_name,
            "specification": item.specification_text,
            "reference_diagram": item.diagrams[0].content if item.diagrams else "",
            "diagram_count": len(item.diagrams),
        }
        for item_id, item in sorted(dataset_store.items())
    ]


def _parse_model(raw_model: Any, *, path: Path) -> AvailableModel:
    """Validates and parses a raw model entry from the catalog.

    Args:
        raw_model: The raw model entry to parse.
        path: The path to the catalog file, used for error reporting.

    Returns:
        A validated AvailableModel dictionary.

    Raises:
        ValueError: If the entry is not a dictionary or contains invalid/missing fields.
    """
    if not isinstance(raw_model, dict):
        raise ValueError(f"Every model catalog entry must be an object: {path}")

    location = raw_model.get("location")
    model_host = raw_model.get("model_host")
    group = raw_model.get("group")
    name = raw_model.get("name")
    model = raw_model.get("model")

    if location not in _MODEL_LOCATIONS:
        raise ValueError(
            "Model catalog entry has invalid location "
            f"{location!r}; expected one of {sorted(_MODEL_LOCATIONS)}."
        )

    if model_host not in _MODEL_HOSTS:
        raise ValueError(
            "Model catalog entry has invalid model_host "
            f"{model_host!r}; expected one of {sorted(_MODEL_HOSTS)}."
        )

    if not isinstance(group, str) or not group.strip():
        raise ValueError("Model catalog entry must have a non-empty string group.")

    if not isinstance(name, str) or not name.strip():
        raise ValueError("Model catalog entry must have a non-empty string name.")

    if not isinstance(model, str) or not model.strip():
        raise ValueError("Model catalog entry must have a non-empty string model.")

    # Capability flags: entries written before they existed get conservative defaults.
    flags: dict[str, bool] = {}
    for flag in _CAPABILITY_FLAGS:
        default = flag == "supports_gcd" and model_host == ModelHost.LLAMACPP.value
        value = raw_model.get(flag, default)
        if not isinstance(value, bool):
            raise ValueError(f"Model catalog entry {model!r} has a non-boolean {flag}.")
        flags[flag] = value

    if flags["supports_gcd"] and model_host != ModelHost.LLAMACPP.value:
        raise ValueError(
            f"Model catalog entry {model!r}: supports_gcd is only valid for llamacpp models."
        )

    prompt_formats = raw_model.get("prompt_formats", [] if flags["embedding"] else ["chat"])
    if not isinstance(prompt_formats, list) or not set(prompt_formats) <= _PROMPT_FORMATS:
        raise ValueError(
            f"Model catalog entry {model!r} has invalid prompt_formats {prompt_formats!r}; "
            f"expected a list of {sorted(_PROMPT_FORMATS)}."
        )

    context_size = raw_model.get("context_size", 0)
    if isinstance(context_size, bool) or not isinstance(context_size, int) or context_size < 0:
        raise ValueError(f"Model catalog entry {model!r} has an invalid context_size.")

    return {
        "location": location,
        "model_host": model_host,
        "group": group.strip(),
        "name": name.strip(),
        "model": model.strip(),
        "supports_system_prompt": flags["supports_system_prompt"],
        "supports_thinking": flags["supports_thinking"],
        "supports_tools": flags["supports_tools"],
        "supports_gcd": flags["supports_gcd"],
        "prompt_formats": list(prompt_formats),
        "context_size": context_size,
        "embedding": flags["embedding"],
    }
