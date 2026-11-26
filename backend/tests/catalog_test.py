"""Tests of the model catalog (resources/models.json) and its capability flags."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from uml_generator.api.catalog import (
    load_available_models,
    load_embedding_models,
    load_model_catalog,
)

MODELS_PATH = Path(__file__).resolve().parents[1] / "resources" / "models.json"
CAPABILITY_FIELDS = {
    "supports_system_prompt": bool,
    "supports_thinking": bool,
    "supports_tools": bool,
    "supports_gcd": bool,
    "prompt_formats": list,
    "context_size": int,
    "embedding": bool,
}


@pytest.mark.parametrize("entry", json.loads(MODELS_PATH.read_text(encoding="utf-8")),
                         ids=lambda entry: entry["model"])
def test_every_entry_declares_its_capabilities(entry: dict) -> None:
    for field, field_type in CAPABILITY_FIELDS.items():
        assert isinstance(entry[field], field_type), field
    assert entry["supports_gcd"] == (entry["model_host"] == "llamacpp" and not entry["embedding"])
    assert set(entry["prompt_formats"]) <= {"chat", "text"}
    assert entry["embedding"] or entry["prompt_formats"]


def test_generation_list_excludes_embedding_models() -> None:
    generation = load_available_models(MODELS_PATH)
    embedding = load_embedding_models(MODELS_PATH)

    assert generation and embedding
    assert not any(model["embedding"] for model in generation)
    assert all(model["embedding"] for model in embedding)
    assert len(generation) + len(embedding) == len(load_model_catalog(MODELS_PATH))


def test_demo_defaults_are_in_the_catalog() -> None:
    models = {model["model"]: model for model in load_model_catalog(MODELS_PATH)}

    qwen3_8b = models["Qwen3-8B-Q4_K_M"]
    assert qwen3_8b["supports_thinking"] and qwen3_8b["supports_tools"] and qwen3_8b["supports_gcd"]
    assert models["Qwen3-Embedding-4B-Q8_0"]["embedding"]


def test_entries_without_capabilities_get_defaults(tmp_path: Path) -> None:
    path = tmp_path / "models.json"
    path.write_text(
        json.dumps(
            [
                {"location": "local", "model_host": "llamacpp", "group": "g", "name": "N", "model": "m"},
                {"location": "remote", "model_host": "openai", "group": "g", "name": "N", "model": "o"},
            ]
        ),
        encoding="utf-8",
    )

    local, remote = load_available_models(path)

    assert local["supports_gcd"] is True and remote["supports_gcd"] is False
    assert local["prompt_formats"] == ["chat"] and local["embedding"] is False


@pytest.mark.parametrize(
    "override, message",
    [
        ({"model_host": "openai", "location": "remote", "supports_gcd": True}, "supports_gcd"),
        ({"prompt_formats": ["json"]}, "prompt_formats"),
        ({"context_size": "8k"}, "context_size"),
        ({"supports_tools": "yes"}, "supports_tools"),
    ],
)
def test_invalid_capabilities_are_rejected(tmp_path: Path, override: dict, message: str) -> None:
    entry = {"location": "local", "model_host": "llamacpp", "group": "g", "name": "N", "model": "m"}
    path = tmp_path / "models.json"
    path.write_text(json.dumps([{**entry, **override}]), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_model_catalog(path)
