"""Model catalog administration contracts (the admin plane of PLAN §3.6).

The catalog itself (:class:`~uml_generator.domains.capabilities.ModelCapabilities`) and the overlay
live in ``uml_generator.domains.capabilities``; these are the request/response shapes of the admin
routes (``GET/PATCH /v1/admin/models``, ``GET/POST /v1/admin/models/probe``) that let admins control
which models the pickers offer (``visible``), how they are labelled (``display_name``), their
capability flags and context limits, and to start the automatic capability check on demand.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import Field, StrictBool, StrictInt, StrictStr

from uml_generator.domains.capabilities import CatalogStatus, ModelCapabilities
from uml_generator.domains.contracts.common import ContractModel
from uml_generator.domains.models import PromptFormat


class ModelUpdate(ContractModel):
    """Admin changes to one catalog model (``PATCH /v1/admin/models/{model_id}``).

    Only the keys present in the request change; a ``null`` value removes the field from the overlay
    entry again (the catalog default applies). The keys mirror
    :data:`~uml_generator.domains.capabilities.MODEL_ADMIN_FIELDS` — ``model``, ``model_host`` and
    ``embedding`` are facts of the model, not preferences, and are not editable here.
    """

    visible: StrictBool | None = Field(
        default=None,
        description="Offer the model in the user-facing pickers (false hides it; saved configurations "
        "referencing it stay valid).",
    )
    display_name: StrictStr | None = Field(
        default=None, min_length=1, max_length=200,
        description="Short label for the pickers (falls back to ``name``).",
    )
    name: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    group: StrictStr | None = Field(default=None, min_length=1, max_length=80)
    quantization: StrictStr | None = Field(
        default=None, min_length=1, max_length=80,
        description="Quantization of the served weights (e.g. Q4_K_XL); informational.",
    )
    supports_system_prompt: StrictBool | None = None
    supports_thinking: StrictBool | None = None
    supports_tools: StrictBool | None = None
    supports_gcd: StrictBool | None = None
    prompt_formats: list[PromptFormat] | None = None
    context_size: StrictInt | None = Field(default=None, ge=1)
    notes: StrictStr | None = Field(default=None, max_length=2000)
    thinking_off_alias: StrictStr | None = Field(default=None, max_length=200)


class ModelProbeRequest(ContractModel):
    """Body of ``POST /v1/admin/models/probe`` (all fields optional).

    Without ``models``, the check runs on the *active* (visible) llama.cpp models: ``all`` re-probes
    every one of them, the default probes only the ones whose capabilities are not verified yet —
    the automatic check the startup probe (``COMPOGEN_MODEL_PROBE``) runs, on demand. ``models``
    forces exactly the given ids (unknown ids are reported as skipped).
    """

    all: StrictBool = Field(
        default=False, description="Re-probe every active model, verified ones included."
    )
    models: list[str] | None = Field(
        default=None, description="Probe exactly these model ids (forced), instead of the active ones."
    )


class ProbeResultInfo(ContractModel):
    """One probed model of a capability-check run."""

    model: str
    status: str = Field(description="ProbeStatus value: verified, load_failed, unreachable, not_chat.")
    error: str | None = None


class ProbeRunStatus(ContractModel):
    """State of the capability-check run started from the admin UI (``GET /v1/admin/models/probe``).

    The run state lives in the gateway process only: a restart forgets the last run (the results
    themselves are persisted in ``models.json``).
    """

    state: str = Field(description="'running' or 'finished'.")
    started_at: datetime
    finished_at: datetime | None = None
    note: str | None = Field(default=None, description="Why nothing was probed (e.g. all verified).")
    error: str | None = Field(default=None, description="Run-level failure (discovery, write, crash).")
    results: list[ProbeResultInfo] = Field(default_factory=list)
    skipped: list[tuple[str, str]] = Field(
        default_factory=list, description="(model, reason) of the models not probed."
    )
    excluded: list[str] = Field(
        default_factory=list, description="Ids added to discovery.exclude_patterns (not_chat results)."
    )
    written: bool = Field(default=False, description="The results were written to models.json.")


class AdminModelsResponse(ContractModel):
    """Response of ``GET /v1/admin/models``: the full catalog (hidden models included)."""

    models: list[ModelCapabilities]
    status: CatalogStatus | None = Field(
        default=None, description="Where the model list came from (endpoint discovery or static overlay)."
    )
    probe: ProbeRunStatus | None = Field(
        default=None, description="The last (or running) capability-check run of this gateway process."
    )
