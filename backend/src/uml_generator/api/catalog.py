from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, TypedDict

from uml_generator.domains.models import ModelHost
from uml_generator.storage.dataset_store import DatasetStore


class AvailableModel(TypedDict):
    location: Literal["remote", "local"]
    model_host: str
    group: str
    name: str
    model: str


class DatasetItemSummary(TypedDict):
    id: str
    group: str
    name: str
    specification: str
    reference_diagram: str
    diagram_count: int


MODELS_PATH = Path("./resources/models.json")
_MODEL_LOCATIONS = {"remote", "local"}
_MODEL_HOSTS = {host.value for host in ModelHost}


def load_available_models(path: Path = MODELS_PATH) -> list[AvailableModel]:
    raw_models = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(raw_models, list):
        raise ValueError(f"Model catalog must be a JSON array: {path}")

    return [_parse_model(raw_model, path=path) for raw_model in raw_models]


def dataset_item_summaries(dataset_store: DatasetStore) -> list[DatasetItemSummary]:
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

    return {
        "location": location,
        "model_host": model_host,
        "group": group.strip(),
        "name": name.strip(),
        "model": model.strip(),
    }
