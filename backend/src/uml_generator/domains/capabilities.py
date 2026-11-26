"""Model capabilities loaded from ``resources/models.json`` (PLAN §3.5).

Capability fields are optional in the catalog. When missing they default as follows:

- ``prompt_formats``: ``["text"]`` for pre-trained models (model id ending in ``-pt`` or containing
  ``-pt-``), ``["chat", "text"]`` for other llama.cpp models (llama-server serves both
  ``/v1/chat/completions`` and ``/v1/completions``), ``["chat"]`` for API models.
- ``supports_system_prompt``: true iff ``"chat"`` is in ``prompt_formats``.
- ``supports_thinking`` / ``supports_tools``: false (must be declared explicitly).
- ``supports_gcd``: true iff ``model_host == "llamacpp"``.
- ``context_size``: unknown (None).
- ``embedding``: false. Embedding models are listed in the catalog but cannot generate, so their
  ``prompt_formats`` default to (and may be) ``[]``; generation models need at least one format.

This module only parses JSON; it never imports inference code.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from pydantic import ConfigDict, Field, model_validator

from uml_generator.domains.contracts.common import ContractModel, ModelLocation
from uml_generator.domains.models import ModelHost, PromptFormat

MODELS_PATH_ENV = "COMPOGEN_MODELS_PATH"
_DEFAULT_RELATIVE_PATH = Path("resources/models.json")
_PRETRAINED_RE = re.compile(r"-pt($|[-_.])", re.IGNORECASE)


class ModelCapabilities(ContractModel):
    """One catalog entry with resolved capability flags (unknown catalog keys are ignored)."""

    model_config = ConfigDict(extra="ignore")

    location: ModelLocation
    model_host: ModelHost
    group: str = Field(min_length=1)
    name: str = Field(min_length=1)
    model: str = Field(min_length=1)

    supports_system_prompt: bool | None = None
    supports_thinking: bool = False
    supports_tools: bool = False
    supports_gcd: bool | None = None
    prompt_formats: list[PromptFormat] | None = None
    context_size: int | None = Field(default=None, ge=1)
    embedding: bool = False

    @model_validator(mode="after")
    def _apply_defaults(self) -> "ModelCapabilities":
        if self.prompt_formats is None:
            if self.embedding:
                self.prompt_formats = []
            elif _PRETRAINED_RE.search(self.model):
                self.prompt_formats = [PromptFormat.TEXT]
            elif self.model_host == ModelHost.LLAMACPP:
                self.prompt_formats = [PromptFormat.CHAT, PromptFormat.TEXT]
            else:
                self.prompt_formats = [PromptFormat.CHAT]
        if not self.prompt_formats and not self.embedding:
            raise ValueError("prompt_formats must not be empty for a generation model.")
        if self.supports_system_prompt is None:
            self.supports_system_prompt = PromptFormat.CHAT in self.prompt_formats
        if self.supports_gcd is None:
            self.supports_gcd = self.model_host == ModelHost.LLAMACPP
        return self

    @property
    def supports_chat(self) -> bool:
        return PromptFormat.CHAT in (self.prompt_formats or [])

    @property
    def can_generate(self) -> bool:
        return not self.embedding


class ModelCatalog(ContractModel):
    models: list[ModelCapabilities]

    def find(self, host: ModelHost | str, model: str) -> ModelCapabilities | None:
        host = ModelHost(host)
        for entry in self.models:
            if entry.model_host == host and entry.model == model:
                return entry
        return None

    def generation_models(self) -> list[ModelCapabilities]:
        return [m for m in self.models if m.can_generate]

    def embedding_models(self) -> list[ModelCapabilities]:
        return [m for m in self.models if m.embedding]


def default_models_path() -> Path:
    """``$COMPOGEN_MODELS_PATH``, else ``./resources/models.json`` (cwd = ``backend/``), else the file
    next to the source tree (``backend/resources/models.json``)."""
    env = os.environ.get(MODELS_PATH_ENV)
    if env:
        return Path(env)
    cwd_path = Path.cwd() / _DEFAULT_RELATIVE_PATH
    if cwd_path.is_file():
        return cwd_path
    return Path(__file__).resolve().parents[3] / _DEFAULT_RELATIVE_PATH


def parse_catalog(raw: Any) -> ModelCatalog:
    if not isinstance(raw, list):
        raise ValueError("Model catalog must be a JSON array.")
    return ModelCatalog(models=[ModelCapabilities.model_validate(entry) for entry in raw])


def load_model_catalog(path: Path | str | None = None) -> ModelCatalog:
    """Load and validate the catalog with capability defaults applied."""
    path = Path(path) if path is not None else default_models_path()
    return parse_catalog(json.loads(path.read_text(encoding="utf-8")))
