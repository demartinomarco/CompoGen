"""Shared building blocks for the service contracts.

Identifiers used across the contracts:

- ``item_id``: dataset item id as produced by ``DatasetItem.make_item_id`` (``<dataset>_<item>``,
  e.g. ``se2_exams_20200904``). This is also the value of ``ModelConfig.dataset_item``.
- ``diagram_id``: diagram id within an item as produced by ``DiagramReference.make_diagram_id``
  (``v<version>_<tag>``, e.g. ``v0_base``). Only ``base`` diagrams are ever exposed as examples or
  search results.
"""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ContractModel(BaseModel):
    """Base class for every contract model.

    Unknown fields are rejected so that typos in client payloads surface as 422 errors instead of
    being silently ignored.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ModelLocation(str, Enum):
    """Where a model is served (mirrors ``location`` in ``resources/models.json``)."""

    LOCAL = "local"
    REMOTE = "remote"


class CalibrationBackend(str, Enum):
    """Embedding backend a calibration was computed with (PLAN §3.2)."""

    ST_HF = "st-hf"
    """In-process sentence-transformers with HF weights (ICSA calibrations)."""
    LLAMACPP_GGUF = "llamacpp-gguf"
    """Remote llama-server ``/v1/embeddings`` with a GGUF build (new calibrations)."""


class CalibrationStatus(str, Enum):
    """Whether a metric's threshold is calibrated for the model (and embedding backend) in use."""

    CALIBRATED = "calibrated"
    PROVISIONAL = "provisional"
    """The metric needs a calibration that does not exist yet for this model/backend (M3 recalibrates)."""
    STALE = "stale"
    """A calibration exists but was computed on another dataset version or another served model (model
    identity reported by the endpoint): the raw score is reported, no decision/π from its threshold."""
    NOT_APPLICABLE = "not_applicable"
    """The metric has no calibrated threshold (e.g. syntax check, heuristics) or is not a metric role."""


class ServiceHealth(ContractModel):
    """Response of ``GET /health`` for every service."""

    status: str = "ok"
    service: str
    version: str
    details: dict[str, Any] | None = Field(
        default=None, description="Service-specific state (search: index build state, version, lexical-only)."
    )


class ErrorDetail(ContractModel):
    """Error payload used by placeholder routes (501) and constraint violations (422)."""

    detail: str
