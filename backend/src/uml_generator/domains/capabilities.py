"""Dynamic model catalog: the one source of truth for models and their capabilities (PLAN §3.5, §3.6).

The catalog is built from two inputs:

- **Discovery**: ``GET {LLAMA_CPP_BASE_URL}/v1/models`` lists the llama.cpp models served by llama-swap /
  llama-server. API models (OpenAI, Gemini, Mistral) are not discovered: they come from the overlay's
  static allow-list and are listed only when the provider key is set.
- **Overlay** (``models.json``, see ``default_models_path``): ``models`` entries matched by exact id and
  ``families`` entries matched by glob pattern (first match wins) give the display name, group and
  capability flags. ``discovery.exclude_patterns`` hide non-text models (ASR, TTS, OCR, ...) and
  ``discovery.embedding_patterns`` (default ``*embed*``) route ids to the embedding list. Discovered ids
  without an entry get conservative defaults (``prompt_formats: ["chat"]``, no thinking, no tools, GCD on)
  and ``unverified: true``.

If the endpoint is not configured or unreachable, the catalog falls back to the overlay's exact llama.cpp
entries, marked ``available: false``. ``CatalogProvider`` caches the result with a TTL (default 300 s,
``COMPOGEN_MODELS_TTL_SECONDS`` or ``discovery.ttl_seconds``) and refreshes it in the background.

Defaults (``generation``, ``judge``, ``embedding``) come from the env (``DEFAULT_GENERATION_MODEL``,
``DEFAULT_JUDGE_MODEL``, ``DEFAULT_EMBEDDING_MODEL``) or the overlay's ``defaults``. A default that is not
served is replaced by the first available compatible model, and ``DefaultModel.fallback`` / ``message``
say so.

Overlay entries may also carry ``visible`` (default true: false hides the model from the user-facing
``/v1/models`` and ``/v1/capabilities`` — e.g. an experimental model — while saved configurations keep
resolving it) and ``display_name`` (the picker's short label; ``name`` stays canonical). The admin plane
(``GET/PATCH /v1/admin/models`` of the gateway) lists the full catalog and writes these fields (and the
capability flags, context size and notes) back into the overlay via ``update_overlay_model``; the
capability probe (``capability_probe``) can be started on demand from there too.

Capability defaults for overlay entries that omit a field:

- ``prompt_formats``: ``["text"]`` for pre-trained models (id ending in ``-pt`` or containing ``-pt-``),
  ``["chat", "text"]`` for other llama.cpp models, ``["chat"]`` for API models, ``[]`` for embeddings.
- ``supports_system_prompt``: true iff ``"chat"`` is in ``prompt_formats``.
- ``supports_thinking`` / ``supports_tools``: false.
- ``supports_gcd``: true iff llama.cpp and not an embedding model.
- ``context_size``: the endpoint's ``context_length`` when discovered, else unknown (None).

This module never imports inference code; HTTP goes through ``requests``.
"""
from __future__ import annotations

import copy
import fnmatch
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from enum import Enum
from importlib import resources
from pathlib import Path
from typing import Any

from pydantic import ConfigDict, Field, StrictBool, StrictInt, ValidationError, model_validator

from uml_generator.domains.contracts.common import CalibrationStatus, ContractModel, ModelLocation
from uml_generator.domains.contracts.evaluation import MetricId, calibration_status
from uml_generator.domains.models import ModelHost, PromptFormat
from uml_generator.env import (
    LLAMA_CPP_API_KEY_VARIABLE,
    LLAMA_CPP_BASE_URL_VARIABLE,
    normalize_openai_base_url,
)

logger = logging.getLogger(__name__)

MODELS_PATH_ENV = "COMPOGEN_MODELS_PATH"
MODELS_TTL_ENV = "COMPOGEN_MODELS_TTL_SECONDS"
MODEL_DISCOVERY_ENV = "COMPOGEN_MODEL_DISCOVERY"
"""Set to ``0`` / ``false`` / ``off`` to skip endpoint discovery (overlay only, ``available: false``)."""

DEFAULT_TTL_SECONDS = 300.0
FAILURE_TTL_SECONDS = 30.0
"""Maximum time an offline fallback is cached before discovery is retried."""
DISCOVERY_TIMEOUT_SECONDS = 5.0

PROVIDER_KEY_VARIABLES: dict[ModelHost, tuple[str, ...]] = {
    ModelHost.OPENAI: ("OPENAI_API_KEY",),
    ModelHost.GEMINI: ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    ModelHost.MISTRAL: ("MISTRAL_API_KEY",),
}
"""API providers and the env variables holding their key (any one is enough)."""

_DEFAULT_RELATIVE_PATH = Path("resources/models.json")
_PACKAGE_DATA = ("uml_generator.data", "models.json")
_PRETRAINED_RE = re.compile(r"-pt($|[-_.])", re.IGNORECASE)
_GROUP_RE = re.compile(r"[a-z]+")


class ModelsFileError(RuntimeError):
    """The overlay file (``models.json``) is missing or invalid."""


# --------------------------------------------------------------------------------------------------
# Catalog entries
# --------------------------------------------------------------------------------------------------


class ModelCapabilities(ContractModel):
    """One catalog model with resolved capability flags (unknown keys are ignored)."""

    model_config = ConfigDict(extra="ignore")

    location: ModelLocation
    model_host: ModelHost
    group: str = Field(min_length=1)
    category: str | None = Field(
        default=None,
        description="Group label of the llama-swap UI (Chat/Audio/Embeddings/Rerank/Decisions), derived "
        "from the endpoint metadata; None when the endpoint publishes nothing to derive from.",
    )
    name: str = Field(min_length=1)
    model: str = Field(min_length=1, description="Model id sent to the endpoint (llama-swap routes on it).")

    supports_system_prompt: bool | None = None
    supports_thinking: bool = False
    supports_tools: bool = False
    supports_gcd: bool | None = None
    prompt_formats: list[PromptFormat] | None = None
    context_size: int | None = Field(default=None, ge=1)
    embedding: bool = False

    available: bool = Field(
        default=True,
        description="Served right now: false when the endpoint is unreachable (offline fallback) or the "
        "model is not checked against it.",
    )
    unverified: bool = Field(
        default=False,
        description="Capability flags were not tested against the endpoint (conservative defaults for "
        "unknown models, or values taken from the endpoint metadata).",
    )
    visible: bool = Field(
        default=True,
        description="Offered to users (``GET /v1/models`` and ``/v1/capabilities`` hide the rest, e.g. OCR "
        "or ASR models of the endpoint); the admin catalog keeps listing hidden models and saved "
        "configurations referencing them stay valid.",
    )
    display_name: str | None = Field(
        default=None,
        description="Short label for the model pickers (falls back to ``name``); ``name`` stays the "
        "canonical full name everywhere else.",
    )
    quantization: str | None = Field(
        default=None,
        description="Quantization of the served weights (e.g. ``Q4_K_XL``, ``BF16``); operator "
        "information for the model info page, not used for routing or capability checks.",
    )
    thinking_off_alias: str | None = Field(
        default=None, description="llama-swap alias of the same model with thinking disabled (e.g. :instant)."
    )
    notes: str | None = None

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
            self.supports_gcd = self.model_host == ModelHost.LLAMACPP and not self.embedding
        if self.supports_gcd and self.model_host != ModelHost.LLAMACPP:
            raise ValueError(f"{self.model!r}: supports_gcd is only valid for llamacpp models.")
        return self

    @property
    def supports_chat(self) -> bool:
        return PromptFormat.CHAT in (self.prompt_formats or [])

    @property
    def can_generate(self) -> bool:
        return not self.embedding


# --------------------------------------------------------------------------------------------------
# Defaults and status
# --------------------------------------------------------------------------------------------------


class ModelRole(str, Enum):
    GENERATION = "generation"
    JUDGE = "judge"
    EMBEDDING = "embedding"


DEFAULT_MODEL_ENV: dict[ModelRole, str] = {
    ModelRole.GENERATION: "DEFAULT_GENERATION_MODEL",
    ModelRole.JUDGE: "DEFAULT_JUDGE_MODEL",
    ModelRole.EMBEDDING: "DEFAULT_EMBEDDING_MODEL",
}

_ROLE_METRICS: dict[ModelRole, tuple[MetricId, ...]] = {
    ModelRole.JUDGE: (MetricId.LLM_JUDGE_SPEC, MetricId.LLM_JUDGE_REFERENCE),
    ModelRole.EMBEDDING: (MetricId.EMBEDDING_SPEC, MetricId.EMBEDDING_REFERENCE, MetricId.GRAPH_SIMILARITY),
}


class DefaultModel(ContractModel):
    """The resolved default model of a role."""

    role: ModelRole
    model: str | None = Field(description="The model to use (None when no compatible model exists).")
    model_host: ModelHost | None = None
    requested: str | None = Field(default=None, description="The configured default.")
    source: str | None = Field(default=None, description="Where the configured default came from: env or models.json.")
    fallback: bool = Field(default=False, description="The configured default is not served; another model is used.")
    available: bool = False
    calibration_status: CalibrationStatus = Field(
        default=CalibrationStatus.NOT_APPLICABLE,
        description="For the judge and embedding roles: whether the metrics using this model are calibrated. "
        "`provisional` when the model has no calibration for the remote `llamacpp-gguf` backend (the M3 "
        "recalibrations cover `embeddinggemma-2` and `qwen3.5-9b`; see `GET /v1/calibrations`).",
    )
    provisional_metrics: list[MetricId] = Field(default_factory=list)
    message: str | None = None


class CatalogDefaults(ContractModel):
    generation: DefaultModel
    judge: DefaultModel
    embedding: DefaultModel


class CatalogSource(str, Enum):
    ENDPOINT = "endpoint"
    """llama.cpp models discovered from the endpoint."""
    OVERLAY = "overlay"
    """Offline fallback: the overlay's static entries (``available: false``)."""


class CatalogStatus(ContractModel):
    source: CatalogSource
    endpoint_configured: bool
    endpoint_reachable: bool | None = Field(default=None, description="None when discovery was not attempted.")
    fetched_at: datetime | None = None
    ttl_seconds: float = DEFAULT_TTL_SECONDS
    excluded_models: list[str] = Field(default_factory=list, description="Discovered ids hidden as non-text models.")
    excluded_categories: dict[str, str] = Field(
        default_factory=dict,
        description="Group label per excluded id (same labels as the llama-swap UI), for the admin view.",
    )
    message: str | None = None


class ModelCatalog(ContractModel):
    models: list[ModelCapabilities]
    defaults: CatalogDefaults | None = None
    status: CatalogStatus | None = None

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

    def visible_models(self) -> list[ModelCapabilities]:
        """The models users may pick: ``visible`` ones only. Hidden models stay in the catalog (the admin
        plane lists them and saved configurations keep resolving them); see ``user_facing``."""
        return [m for m in self.models if m.visible]

    def default(self, role: ModelRole | str) -> DefaultModel | None:
        if self.defaults is None:
            return None
        return getattr(self.defaults, ModelRole(role).value)


# --------------------------------------------------------------------------------------------------
# Overlay (models.json)
# --------------------------------------------------------------------------------------------------


class _OverlayEntry(ContractModel):
    # Unknown keys are ignored (forward compatibility, as before); known keys are strictly typed.
    model_config = ConfigDict(extra="ignore")

    model_host: ModelHost = ModelHost.LLAMACPP
    location: ModelLocation | None = None
    group: str | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, min_length=1)
    supports_system_prompt: StrictBool | None = None
    supports_thinking: StrictBool | None = None
    supports_tools: StrictBool | None = None
    supports_gcd: StrictBool | None = None
    prompt_formats: list[PromptFormat] | None = None
    context_size: StrictInt | None = Field(default=None, ge=1)
    embedding: StrictBool | None = None
    unverified: StrictBool | None = None
    visible: StrictBool | None = None
    display_name: str | None = Field(default=None, min_length=1)
    quantization: str | None = Field(default=None, min_length=1)
    thinking_off_alias: str | None = None
    notes: str | None = None

    def capability_fields(self) -> dict[str, Any]:
        """The fields set in the overlay, without matching keys (``model`` / ``pattern``)."""
        return self.model_dump(exclude_none=True, exclude={"model", "pattern"})


class OverlayModel(_OverlayEntry):
    """Exact-id entry. Also the offline fallback for llama.cpp, and the allow-list for API models."""

    model: str = Field(min_length=1)
    group: str = Field(min_length=1)
    name: str = Field(min_length=1)


class OverlayFamily(_OverlayEntry):
    """Glob-pattern entry (``fnmatch``, case-insensitive), applied to discovered ids without an exact entry."""

    pattern: str = Field(min_length=1)


class OverlayDefaults(ContractModel):
    generation_model: str | None = None
    judge_model: str | None = None
    embedding_model: str | None = None


class OverlayDiscovery(ContractModel):
    ttl_seconds: float = Field(default=DEFAULT_TTL_SECONDS, ge=0)
    embedding_patterns: list[str] = Field(default_factory=lambda: ["*embed*"])
    exclude_patterns: list[str] = Field(default_factory=list)


class ModelOverlay(ContractModel):
    """Parsed ``models.json``. Keys starting with ``$`` (comments) are ignored."""

    version: int = 2
    defaults: OverlayDefaults = Field(default_factory=OverlayDefaults)
    discovery: OverlayDiscovery = Field(default_factory=OverlayDiscovery)
    models: list[OverlayModel] = Field(default_factory=list)
    families: list[OverlayFamily] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _drop_comments(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if not str(k).startswith("$")}
        return data

    @model_validator(mode="after")
    def _validate_entries(self) -> "ModelOverlay":
        # Exact entries must resolve to valid catalog models (e.g. GCD only for llama.cpp).
        for entry in self.models:
            _from_overlay(entry, entry.model)
        return self

    def exact(self, host: ModelHost, model_id: str) -> OverlayModel | None:
        for entry in self.models:
            if entry.model_host == host and entry.model == model_id:
                return entry
        return None

    def family(self, model_id: str) -> OverlayFamily | None:
        for entry in self.families:
            if _glob(model_id, entry.pattern):
                return entry
        return None


def _glob(value: str, pattern: str) -> bool:
    return fnmatch.fnmatchcase(value.lower(), pattern.lower())


def packaged_models_path() -> Path:
    """The overlay copy bundled with the ``uml_generator`` package (``uml_generator/data/models.json``).

    Works for non-editable installs; the seed tool (``uml_generator.tools.seed_model_catalog``) copies
    it to a writable ``$COMPOGEN_MODELS_PATH`` on first start-up.
    """
    package, name = _PACKAGE_DATA
    try:
        return Path(str(resources.files(package).joinpath(name)))
    except (ModuleNotFoundError, TypeError):  # pragma: no cover - broken install
        return Path(__file__).resolve().parents[1] / "data" / name


def default_models_path() -> Path:
    """Path of the overlay file.

    Lookup order: ``$COMPOGEN_MODELS_PATH``; ``./resources/models.json`` (cwd = ``backend/``, where it is a
    symlink to the packaged file, or a file mounted by a deployment); the copy packaged with
    ``uml_generator`` (``uml_generator/data/models.json``), which also works for non-editable installs.
    """
    env = os.environ.get(MODELS_PATH_ENV)
    if env:
        return Path(env).expanduser()
    cwd_path = Path.cwd() / _DEFAULT_RELATIVE_PATH
    if cwd_path.is_file() and not _is_unresolved_symlink_stub(cwd_path):
        return cwd_path
    return packaged_models_path()


def _is_unresolved_symlink_stub(path: Path) -> bool:
    """True for the plain-text placeholder git writes instead of a symlink (Windows, ``core.symlinks=false``):
    a tiny file holding the link target. Such a file is skipped in favour of the packaged copy."""
    try:
        if path.is_symlink() or path.stat().st_size > 512:
            return False
        return path.read_text(encoding="utf-8").strip().endswith("models.json")
    except (OSError, UnicodeDecodeError):
        return False


def parse_overlay(raw: Any) -> ModelOverlay:
    """Parse ``models.json`` content: the overlay object, or a legacy list of model entries."""
    if isinstance(raw, list):
        raw = {"models": raw}
    if not isinstance(raw, dict):
        raise ValueError("Model catalog must be a JSON object (overlay) or a JSON array of models.")
    return ModelOverlay.model_validate(raw)


def load_overlay(path: Path | str | None = None) -> ModelOverlay:
    """Load and validate the overlay file.

    Raises:
        ModelsFileError: If the file is missing, not JSON, or invalid.
    """
    path = Path(path) if path is not None else default_models_path()
    if not path.is_file():
        raise ModelsFileError(
            f"Model catalog file not found: {path}. Set {MODELS_PATH_ENV} to the models.json overlay "
            "(the packaged copy is uml_generator/data/models.json)."
        )
    try:
        return parse_overlay(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise ModelsFileError(f"Invalid model catalog file {path}: {exc}") from exc


# --------------------------------------------------------------------------------------------------
# Writing the overlay (probe write-back and the admin model management share this writer)
# --------------------------------------------------------------------------------------------------


_OVERLAY_WIDTH = 80
"""Prettier's default print width. The overlay is prettier-formatted and the writer below keeps
that style, so updates produce minimal diffs (short scalar arrays stay inline)."""


def _dumps(value: Any, indent: int = 0, col: int = 0) -> str:
    """JSON text in the overlay's prettier style: 2-space indent, scalar arrays inline while they
    fit the width, one element per line otherwise. Byte-equivalent to ``prettier --parser json``
    for the overlay's shapes (verified against it)."""
    pad = " " * indent
    if isinstance(value, Mapping):
        if not value:
            return "{}"
        items = []
        for key, item in value.items():
            key_json = json.dumps(str(key), ensure_ascii=False)
            items.append(f"{pad}  {key_json}: {_dumps(item, indent + 2, indent + 2 + len(key_json) + 2)}")
        return "{\n" + ",\n".join(items) + "\n" + pad + "}"
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        if all(isinstance(item, (str, int, float, bool)) or item is None for item in value):
            inline = json.dumps(list(value), ensure_ascii=False)
            if col + len(inline) <= _OVERLAY_WIDTH:
                return inline
        items = [f"{pad}  {_dumps(item, indent + 2, indent + 2)}" for item in value]
        return "[\n" + ",\n".join(items) + "\n" + pad + "]"
    return json.dumps(value, ensure_ascii=False)


def write_overlay(path: Path, raw: Mapping[str, Any]) -> None:
    """Write the overlay atomically (temp file + rename) in its prettier style.

    A symlink is followed: the repository ships ``resources/models.json`` as a link to the packaged
    file, and renaming over the link itself would replace it with a regular file.
    """
    if path.is_symlink():
        path = path.resolve()
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    tmp.write_text(_dumps(raw) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------------------------------
# Updating the overlay (admin model management: visibility, display names, capabilities)
# --------------------------------------------------------------------------------------------------


class OverlayUpdateError(ValueError):
    """An admin update would make the overlay invalid (the admin route reports it as 422)."""


#: The overlay fields the admin model updates may change (mirrors the ``ModelUpdate`` contract;
#: ``model``/``model_host``/``embedding`` are facts of the model, not preferences, and stay put).
MODEL_ADMIN_FIELDS = frozenset({
    "visible", "display_name", "quantization", "name", "group",
    "supports_system_prompt", "supports_thinking", "supports_tools", "supports_gcd",
    "prompt_formats", "context_size", "notes", "thinking_off_alias",
})


def overlay_defaults(model: ModelCapabilities) -> dict[str, Any]:
    """The overlay entry a catalog model resolves to today (the seed for a new exact entry when an
    admin edits a discovered model that only a family pattern or the defaults describe)."""
    fields: dict[str, Any] = {
        "model_host": model.model_host,
        "group": model.group,
        "name": model.name,
        "visible": model.visible,
        "display_name": model.display_name,
        "supports_system_prompt": model.supports_system_prompt,
        "supports_thinking": model.supports_thinking,
        "supports_tools": model.supports_tools,
        "supports_gcd": model.supports_gcd,
        "prompt_formats": list(model.prompt_formats or []),
        "context_size": model.context_size,
        "unverified": model.unverified,
        "thinking_off_alias": model.thinking_off_alias,
        "quantization": model.quantization,
        "notes": model.notes,
    }
    if model.embedding:
        fields["embedding"] = True
    return {key: value for key, value in fields.items() if value is not None}


def update_overlay_model(
    path: Path | str,
    model_id: str,
    updates: Mapping[str, Any],
    *,
    defaults: Mapping[str, Any] | None = None,
) -> OverlayModel:
    """Apply ``updates`` to the exact overlay entry of ``model_id`` and write the file (atomically).

    A ``None`` value removes the key from the entry (the catalog default applies again); unknown keys
    are rejected. When the model has no exact entry yet (a discovered model described only by a family
    pattern or the defaults), one is created, seeded with ``defaults`` (see ``overlay_defaults``) so
    the resolved capabilities do not shift under the admin. The whole overlay is re-validated before
    writing; a merged entry that does not validate is rejected without touching the file.

    Returns:
        The validated overlay entry after the update.

    Raises:
        ModelsFileError: The overlay file is missing or unreadable.
        OverlayUpdateError: An update key is unknown or the merged overlay is invalid.
    """
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ModelsFileError(f"Model catalog file not found: {path}. Set {MODELS_PATH_ENV}.") from exc
    except json.JSONDecodeError as exc:
        raise ModelsFileError(f"Invalid model catalog file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ModelsFileError(f"Invalid model catalog file {path}: expected a JSON object.")

    unknown = set(updates) - MODEL_ADMIN_FIELDS
    if unknown:
        raise OverlayUpdateError(f"Unknown model fields: {', '.join(sorted(unknown))}.")

    new = copy.deepcopy(raw)
    models = new.get("models")
    if not isinstance(models, list):
        models = new["models"] = []
    # Match by id: ids are unique across hosts in practice, the first exact match wins.
    entry = next(
        (item for item in models if isinstance(item, dict) and item.get("model") == model_id),
        None,
    )
    if entry is None:
        entry = {"model": model_id}
        if defaults:
            entry.update({key: value for key, value in defaults.items() if key != "model"})
        entry.setdefault("group", _derive_group(model_id))
        entry.setdefault("name", model_id)
        models.append(entry)
    for key, value in updates.items():
        if value is None:
            entry.pop(key, None)
        else:
            entry[key] = value

    try:
        overlay = ModelOverlay.model_validate(new)
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first.get("loc", ()))
        raise OverlayUpdateError(f"Invalid update for {model_id!r}: {first.get('msg')} ({field}).") from exc
    write_overlay(path, new)
    updated = next(item for item in overlay.models if item.model == model_id)
    return updated


def overlay_entry_capabilities(entry: OverlayModel, **extra: Any) -> ModelCapabilities:
    """The catalog model an exact overlay entry resolves to (``available`` and friends via ``extra``)."""
    return _from_overlay(entry, entry.model, **extra)


def user_facing(catalog: ModelCatalog) -> ModelCatalog:
    """The catalog as users see it: ``visible`` models only. The admin plane lists the full catalog and
    saved configurations keep resolving hidden models (the generation plane validates against the
    full catalog); hidden models are simply not offered in the pickers anymore."""
    return catalog.model_copy(update={"models": catalog.visible_models()})


# --------------------------------------------------------------------------------------------------
# Building the catalog
# --------------------------------------------------------------------------------------------------


def _location(host: ModelHost) -> ModelLocation:
    return ModelLocation.LOCAL if host == ModelHost.LLAMACPP else ModelLocation.REMOTE


def _from_overlay(entry: _OverlayEntry, model_id: str, **extra: Any) -> ModelCapabilities:
    fields = {**extra, **entry.capability_fields()}
    fields.setdefault("location", _location(entry.model_host))
    fields["model"] = model_id
    return ModelCapabilities.model_validate(fields)


def provider_has_key(host: ModelHost, environ: Mapping[str, str]) -> bool:
    return any(environ.get(variable) for variable in PROVIDER_KEY_VARIABLES.get(host, ()))


def _mapping(value: Any) -> Mapping[str, Any]:
    """``value`` if it is a mapping, else an empty one (endpoint metadata is not trusted to be well-formed)."""
    return value if isinstance(value, Mapping) else {}


def _endpoint_context(meta: Mapping[str, Any]) -> int | None:
    for value in (meta.get("context_length"), _mapping(meta.get("meta")).get("n_ctx")):
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _endpoint_says_embedding(meta: Mapping[str, Any]) -> bool:
    return bool(_mapping(meta.get("capabilities")).get("embeddings"))


# Purpose labels the endpoint publishes (llama-swap fills them per model): a model whose
# metadata says so is not text chat, whatever its id is called — ids change between releases,
# the labels ship with the model. ``exclude_patterns`` stay as the operator's override.
# They only decide when the endpoint does not declare an output modality: a model that writes
# text is a text model even with extra labels (a multimodal chat model can transcribe audio
# without being an audio tool).
_NON_TEXT_CAPABILITIES = frozenset({"audio_speech", "audio_transcriptions", "reranker"})
_NON_TEXT_CATEGORIES = frozenset({"ocr", "asr", "tts", "stt", "transcribe", "align", "music"})


def _endpoint_says_non_text(meta: Mapping[str, Any]) -> bool:
    """True when the endpoint metadata says the model neither reads nor writes text (audio, decisions, ...)."""
    architecture = _mapping(meta.get("architecture"))
    inputs = architecture.get("input_modalities")
    outputs = architecture.get("output_modalities")
    if isinstance(inputs, list) and inputs and "text" not in inputs:
        return True
    if isinstance(outputs, list) and outputs:
        return "text" not in outputs and not _endpoint_says_embedding(meta)
    capabilities = _mapping(meta.get("capabilities"))
    if any(capabilities.get(name) is True for name in _NON_TEXT_CAPABILITIES):
        return True
    category = _mapping(_mapping(meta.get("meta")).get("llamaswap")).get("category")
    return isinstance(category, str) and category.lower() in _NON_TEXT_CATEGORIES


def _swap_category(meta: Mapping[str, Any]) -> str:
    """The class label of the llama-swap UI's Models list (Chat/Image/Video/Audio/Embeddings/
    Rerank/Decisions), derived the same way the UI does — from the capability flags and modality
    lists the endpoint already serves, never from the model id. The class names are not on the
    wire, only their inputs; this mirrors the UI's ``modelClasses.ts`` (most-specific first: a
    speech model also outputs text, omni chat models with audio input stay Chat, the explicit
    embeddings flag wins over a text->text discovery result)."""
    capabilities = _mapping(meta.get("capabilities"))
    outputs = _mapping(meta.get("architecture")).get("output_modalities")
    outputs = outputs if isinstance(outputs, list) else []
    if "decisions" in outputs:
        return "Decisions"
    if capabilities.get("reranker") is True:
        return "Rerank"
    if capabilities.get("image_generation") is True or capabilities.get("image_to_image") is True:
        return "Image"
    if "image" in outputs:
        return "Image"
    if "video" in outputs:
        return "Video"
    if capabilities.get("audio_speech") is True or "audio" in outputs:
        return "Audio"
    if capabilities.get("embeddings") is True:
        return "Embeddings"
    return "Chat"


def classify_discovered(
    overlay: ModelOverlay, discovered: list[Mapping[str, Any]]
) -> tuple[list[ModelCapabilities], list[str], dict[str, str]]:
    """Turn the endpoint's ``/v1/models`` entries into catalog models.

    Returns:
        ``(models, excluded_ids, excluded_categories)``, in endpoint order; the categories map
        carries the llama-swap UI group label of each excluded id.
    """
    models: list[ModelCapabilities] = []
    excluded: list[str] = []
    excluded_categories: dict[str, str] = {}
    seen: set[str] = set()
    for meta in discovered:
        model_id = meta.get("id")
        if not isinstance(model_id, str) or not model_id or model_id in seen:
            continue
        seen.add(model_id)
        endpoint_fields: dict[str, Any] = {}
        context = _endpoint_context(meta)
        if context is not None:
            endpoint_fields["context_size"] = context

        exact = overlay.exact(ModelHost.LLAMACPP, model_id)
        if exact is not None:
            models.append(_from_overlay(exact, model_id, category=_swap_category(meta), **endpoint_fields))
            continue

        if any(_glob(model_id, p) for p in overlay.discovery.exclude_patterns) or _endpoint_says_non_text(meta):
            excluded.append(model_id)
            excluded_categories[model_id] = _swap_category(meta)
            continue

        display = meta.get("name") if isinstance(meta.get("name"), str) and meta.get("name") else model_id
        family = overlay.family(model_id)
        embedding = (
            any(_glob(model_id, p) for p in overlay.discovery.embedding_patterns)
            or _endpoint_says_embedding(meta)
        )
        if family is not None:
            fields: dict[str, Any] = {
                "name": display, "unverified": True, "category": _swap_category(meta), **endpoint_fields,
            }
            if family.group is None:
                fields["group"] = _derive_group(model_id)
            entry = family
            if embedding and family.embedding is None:
                # An embedding model matched by a generation family: keep only its descriptive fields.
                entry = family.model_copy(update={
                    key: None for key in _GENERATION_FIELDS
                })
                fields["embedding"] = True
            models.append(_from_overlay(entry, model_id, **fields))
            continue

        # Unknown model: conservative defaults.
        models.append(ModelCapabilities(
            location=ModelLocation.LOCAL,
            model_host=ModelHost.LLAMACPP,
            group=_derive_group(model_id),
            category=_swap_category(meta),
            name=display,
            model=model_id,
            supports_system_prompt=not embedding,
            supports_thinking=False,
            supports_tools=False,
            supports_gcd=not embedding,
            prompt_formats=[] if embedding else [PromptFormat.CHAT],
            embedding=embedding,
            unverified=True,
            **endpoint_fields,
        ))
    return models, excluded, excluded_categories


_GENERATION_FIELDS = (
    "supports_system_prompt", "supports_thinking", "supports_tools", "supports_gcd", "prompt_formats",
    "thinking_off_alias",
)


def _derive_group(model_id: str) -> str:
    match = _GROUP_RE.match(model_id.lower())
    return match.group(0) if match else "other"


def resolve_defaults(
    models: list[ModelCapabilities], overlay: ModelOverlay, environ: Mapping[str, str]
) -> CatalogDefaults:
    """Resolve the default model of each role (see the module docstring)."""
    configured = {
        ModelRole.GENERATION: overlay.defaults.generation_model,
        ModelRole.JUDGE: overlay.defaults.judge_model,
        ModelRole.EMBEDDING: overlay.defaults.embedding_model,
    }
    return CatalogDefaults(**{
        role.value: _resolve_default(role, configured[role], models, environ) for role in ModelRole
    })


def _compatible(role: ModelRole, model: ModelCapabilities) -> bool:
    if role == ModelRole.EMBEDDING:
        return model.embedding
    return model.can_generate and model.supports_chat


def _resolve_default(
    role: ModelRole, configured: str | None, models: list[ModelCapabilities], environ: Mapping[str, str]
) -> DefaultModel:
    env_value = environ.get(DEFAULT_MODEL_ENV[role]) or None
    requested = env_value or configured
    source = "env" if env_value else ("models.json" if configured else None)
    compatible = [m for m in models if _compatible(role, m)]
    candidate = next((m for m in compatible if m.model == requested), None)

    chosen, fallback, message = candidate, False, None
    if candidate is None or not candidate.available:
        # Verified models first, then the rest, in catalog order.
        served = sorted((m for m in compatible if m.available), key=lambda m: m.unverified)
        if served:
            chosen, fallback = served[0], True
            reason = "is not served" if candidate is None else "is not available"
            message = (
                f"Default {role.value} model {requested!r} {reason}; using {chosen.model!r} instead."
                if requested else f"No default {role.value} model configured; using {chosen.model!r}."
            )
        elif candidate is not None:
            message = f"Default {role.value} model {requested!r} is not available (endpoint unreachable?)."
        else:
            message = f"No {role.value} model is available."

    status = CalibrationStatus.NOT_APPLICABLE
    provisional: list[MetricId] = []
    if role in _ROLE_METRICS and chosen is not None:
        statuses = {
            metric: calibration_status(
                metric,
                judge_model=chosen.model if role == ModelRole.JUDGE else None,
                embedding_model=chosen.model if role == ModelRole.EMBEDDING else None,
            )
            for metric in _ROLE_METRICS[role]
        }
        provisional = [m for m, s in statuses.items() if s == CalibrationStatus.PROVISIONAL]
        status = CalibrationStatus.PROVISIONAL if provisional else CalibrationStatus.CALIBRATED

    return DefaultModel(
        role=role,
        model=chosen.model if chosen else None,
        model_host=chosen.model_host if chosen else None,
        requested=requested,
        source=source,
        fallback=fallback,
        available=bool(chosen and chosen.available),
        calibration_status=status,
        provisional_metrics=provisional,
        message=message,
    )


def build_catalog(
    overlay: ModelOverlay,
    discovered: list[Mapping[str, Any]] | None,
    *,
    environ: Mapping[str, str] | None = None,
    endpoint_configured: bool = True,
    message: str | None = None,
    ttl_seconds: float = DEFAULT_TTL_SECONDS,
) -> ModelCatalog:
    """Merge discovery and overlay into a catalog (pure function).

    Args:
        overlay: The parsed ``models.json``.
        discovered: The endpoint's ``/v1/models`` ``data`` entries, or None when discovery was not possible
            (offline fallback to the overlay's exact llama.cpp entries, ``available: false``).
        environ: Environment for provider keys and default overrides (default ``os.environ``).
        endpoint_configured: Whether ``LLAMA_CPP_BASE_URL`` is set (reported in the status).
        message: Status message (e.g. why discovery failed).
        ttl_seconds: Reported cache TTL.
    """
    environ = os.environ if environ is None else environ
    excluded: list[str] = []
    excluded_categories: dict[str, str] = {}
    if discovered is not None:
        models, excluded, excluded_categories = classify_discovered(overlay, discovered)
        source = CatalogSource.ENDPOINT
    else:
        models = [
            _from_overlay(entry, entry.model, available=False)
            for entry in overlay.models
            if entry.model_host == ModelHost.LLAMACPP
        ]
        source = CatalogSource.OVERLAY

    for entry in overlay.models:
        if entry.model_host in (ModelHost.LLAMACPP, ModelHost.IDENTITY):
            continue
        if provider_has_key(entry.model_host, environ):
            models.append(_from_overlay(entry, entry.model))

    return ModelCatalog(
        models=models,
        defaults=resolve_defaults(models, overlay, environ),
        status=CatalogStatus(
            source=source,
            endpoint_configured=endpoint_configured,
            endpoint_reachable=(discovered is not None) if endpoint_configured and message != _DISABLED else None,
            fetched_at=datetime.now(timezone.utc),
            ttl_seconds=ttl_seconds,
            excluded_models=excluded,
            excluded_categories=excluded_categories,
            message=message,
        ),
    )


_DISABLED = f"Endpoint discovery is disabled ({MODEL_DISCOVERY_ENV})."


def fetch_endpoint_models(
    base_url: str,
    api_key: str | None = None,
    *,
    timeout: float = DISCOVERY_TIMEOUT_SECONDS,
    session: Any = None,
) -> list[dict[str, Any]]:
    """``GET {base_url}/v1/models`` (``base_url`` with or without ``/v1``).

    Raises:
        RuntimeError: On HTTP errors or an unexpected payload. The message never contains the URL or key.
    """
    import requests

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    http = session or requests
    try:
        response = http.get(f"{normalize_openai_base_url(base_url)}/models", headers=headers, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - network errors carry the URL; report the type only
        raise RuntimeError(f"model discovery failed: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise RuntimeError(f"model discovery failed with HTTP {response.status_code}")
    try:
        data = response.json().get("data")
    except Exception:  # noqa: BLE001
        data = None
    if not isinstance(data, list):
        raise RuntimeError("model discovery returned an unexpected payload")
    return [item for item in data if isinstance(item, dict)]


def _discovery_enabled(environ: Mapping[str, str]) -> bool:
    return environ.get(MODEL_DISCOVERY_ENV, "1").strip().lower() not in {"0", "false", "off", "no"}


def _ttl(overlay: ModelOverlay, environ: Mapping[str, str]) -> float:
    value = environ.get(MODELS_TTL_ENV)
    if value:
        try:
            return max(0.0, float(value))
        except ValueError:
            logger.warning("Ignoring invalid %s.", MODELS_TTL_ENV)
    return overlay.discovery.ttl_seconds


Fetcher = Callable[[str, str | None], list[dict[str, Any]]]


def discover_catalog(
    overlay: ModelOverlay,
    *,
    environ: Mapping[str, str] | None = None,
    fetcher: Fetcher | None = None,
) -> ModelCatalog:
    """Discover the endpoint's models (if configured and reachable) and build the catalog."""
    environ = os.environ if environ is None else environ
    ttl = _ttl(overlay, environ)
    base_url = environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
    if not base_url:
        return build_catalog(overlay, None, environ=environ, endpoint_configured=False, ttl_seconds=ttl,
                             message=f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set: llama.cpp models are unavailable.")
    if not _discovery_enabled(environ):
        return build_catalog(overlay, None, environ=environ, ttl_seconds=ttl, message=_DISABLED)
    fetch = fetcher or fetch_endpoint_models
    try:
        discovered = fetch(base_url, environ.get(LLAMA_CPP_API_KEY_VARIABLE) or None)
    except Exception as exc:  # noqa: BLE001 - any failure means offline fallback
        text = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        logger.warning("Model discovery failed (%s); using the static overlay.", text)
        return build_catalog(overlay, None, environ=environ, ttl_seconds=ttl,
                             message=f"The llama.cpp endpoint is unreachable ({text}); showing the static catalog.")
    try:
        return build_catalog(overlay, discovered, environ=environ, ttl_seconds=ttl)
    except (ValidationError, ValueError, TypeError, AttributeError) as exc:
        # A served entry the overlay can't turn into a valid model (e.g. a family that doesn't fit it).
        logger.warning("Model discovery returned unusable entries (%s); using the static overlay.",
                       type(exc).__name__)
        return build_catalog(overlay, None, environ=environ, ttl_seconds=ttl,
                             message="The llama.cpp endpoint returned unusable model entries; showing the static catalog.")


# --------------------------------------------------------------------------------------------------
# Cached provider
# --------------------------------------------------------------------------------------------------


class CatalogProvider:
    """TTL cache of the discovered catalog with background refresh (stale-while-revalidate).

    The first call discovers synchronously. Later calls return the cached catalog; once it is older than
    the TTL, a background thread refreshes it (``background_refresh=False`` refreshes inline). Offline
    fallbacks are retried after at most ``FAILURE_TTL_SECONDS``. A changed overlay file invalidates the cache.
    """

    def __init__(
        self,
        path: Path | str | None = None,
        *,
        environ: Mapping[str, str] | None = None,
        fetcher: Fetcher | None = None,
        clock: Callable[[], float] = time.monotonic,
        background_refresh: bool = True,
    ) -> None:
        self._path = Path(path) if path is not None else None
        self._environ = environ
        self._fetcher = fetcher
        self._clock = clock
        self._background = background_refresh
        self._lock = threading.Lock()
        self._catalog: ModelCatalog | None = None
        self._expires_at = 0.0
        self._overlay_key: tuple[str, int] | None = None
        self._refreshing: threading.Thread | None = None

    @property
    def path(self) -> Path:
        return self._path if self._path is not None else default_models_path()

    def _overlay_signature(self) -> tuple[str, int]:
        path = self.path
        try:
            return str(path), path.stat().st_mtime_ns
        except OSError:
            return str(path), -1

    def get(self) -> ModelCatalog:
        """The current catalog (raises ``ModelsFileError`` if the overlay is missing or invalid)."""
        with self._lock:
            catalog = self._catalog
            fresh = self._clock() < self._expires_at and self._overlay_key == self._overlay_signature()
            if catalog is not None and fresh:
                return catalog
            if catalog is not None and self._background and self._overlay_key == self._overlay_signature():
                if self._refreshing is None or not self._refreshing.is_alive():
                    self._refreshing = threading.Thread(target=self._refresh_quietly, daemon=True,
                                                        name="model-catalog-refresh")
                    self._refreshing.start()
                return catalog
        return self.refresh()

    def refresh(self) -> ModelCatalog:
        """Rebuild the catalog now."""
        signature = self._overlay_signature()
        overlay = load_overlay(self.path)
        catalog = discover_catalog(overlay, environ=self._environ, fetcher=self._fetcher)
        ttl = catalog.status.ttl_seconds if catalog.status else DEFAULT_TTL_SECONDS
        if catalog.status and catalog.status.source == CatalogSource.OVERLAY and catalog.status.endpoint_configured:
            ttl = min(ttl, FAILURE_TTL_SECONDS)
        with self._lock:
            self._catalog = catalog
            self._expires_at = self._clock() + ttl
            self._overlay_key = signature
        return catalog

    def wait_for_refresh(self, timeout: float | None = None) -> None:
        """Wait for a running background refresh (tests)."""
        thread = self._refreshing
        if thread is not None:
            thread.join(timeout)

    def invalidate(self) -> None:
        with self._lock:
            self._catalog = None
            self._expires_at = 0.0

    def _refresh_quietly(self) -> None:
        try:
            self.refresh()
        except Exception:  # noqa: BLE001 - keep serving the cached catalog
            logger.exception("Background model catalog refresh failed.")
            with self._lock:  # retry later, not on every request
                self._expires_at = self._clock() + FAILURE_TTL_SECONDS


_PROVIDER: CatalogProvider | None = None
_PROVIDER_LOCK = threading.Lock()


def get_catalog_provider() -> CatalogProvider:
    """The process-wide provider (reads ``os.environ`` at each refresh)."""
    global _PROVIDER
    with _PROVIDER_LOCK:
        if _PROVIDER is None:
            _PROVIDER = CatalogProvider()
        return _PROVIDER


def set_catalog_provider(provider: CatalogProvider | None) -> None:
    """Replace (or reset with None) the process-wide provider (tests, app wiring)."""
    global _PROVIDER
    with _PROVIDER_LOCK:
        _PROVIDER = provider


def get_catalog() -> ModelCatalog:
    """The current dynamic catalog (cached)."""
    return get_catalog_provider().get()


# --------------------------------------------------------------------------------------------------
# Static helpers (no network)
# --------------------------------------------------------------------------------------------------


def parse_catalog(raw: Any, *, environ: Mapping[str, str] | None = None) -> ModelCatalog:
    """Static catalog from ``models.json`` content (no discovery).

    A legacy JSON array lists every entry as is (``available: true``, API models included regardless of
    keys): it is used by tests and fixtures. An overlay object gives the offline view (``build_catalog``
    with no discovered models).
    """
    if isinstance(raw, list):
        overlay = parse_overlay(raw)
        models = [_from_overlay(entry, entry.model) for entry in overlay.models]
        return ModelCatalog(models=models, defaults=resolve_defaults(models, overlay, environ or {}))
    if not isinstance(raw, dict):
        raise ValueError("Model catalog must be a JSON array.")
    return build_catalog(parse_overlay(raw), None, environ=environ, endpoint_configured=False,
                         message="Static catalog (no discovery).")


def load_model_catalog(path: Path | str | None = None, *, environ: Mapping[str, str] | None = None) -> ModelCatalog:
    """Static catalog of the overlay file (no discovery; see ``parse_catalog``). Use ``get_catalog`` for the
    dynamic one."""
    path = Path(path) if path is not None else default_models_path()
    if not path.is_file():
        raise ModelsFileError(f"Model catalog file not found: {path}. Set {MODELS_PATH_ENV}.")
    return parse_catalog(json.loads(path.read_text(encoding="utf-8")), environ=environ)


def configured_default(role: ModelRole | str, *, path: Path | str | None = None,
                       environ: Mapping[str, str] | None = None) -> str | None:
    """The configured default of a role (env, else ``models.json``), without discovery or fallback."""
    role = ModelRole(role)
    environ = os.environ if environ is None else environ
    env_value = environ.get(DEFAULT_MODEL_ENV[role])
    if env_value:
        return env_value
    defaults = load_overlay(path).defaults
    return {
        ModelRole.GENERATION: defaults.generation_model,
        ModelRole.JUDGE: defaults.judge_model,
        ModelRole.EMBEDDING: defaults.embedding_model,
    }[role]
