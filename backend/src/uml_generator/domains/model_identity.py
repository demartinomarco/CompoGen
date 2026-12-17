"""Model identity as reported by the llama.cpp endpoint (llama-swap / llama-server), for calibration provenance.

A calibration records the identity of the model it was computed with; at lookup the identity of the model
served now is compared with it (``domains/contracts/evaluation.py``). The identity is a small dict built
from the endpoint's ``GET /v1/models`` entry of the model:

- ``served_model``: the served id;
- ``file``: the model file name (basename only, never a path), when the server reports one;
- ``quantization``: the quantization (reported, or parsed from the file name / id, e.g. ``Q4_K_M``);
- ``n_params``, ``size_bytes``, ``n_embd``, ``n_vocab``, ``n_ctx_train``: llama-server ``meta`` fields.

Fields that change without the weights changing (``created``, ``owned_by``, the server build) are not part of
the identity. Two identities are compared on the fields both of them know; with no common field the
comparison is inconclusive (never "stale").

llama-swap's own ``/v1/models`` lists only the ids. When an entry has no ``file``, the identity is completed
from the model's llama-server through llama-swap's pass-through (``/upstream/<model>/v1/models``: ``meta`` with
quantization, size, parameters, vocabulary; ``/upstream/<model>/props``: ``model_path`` → ``file``). That
request **starts the model if it isn't loaded** — so it is only made where the model is going to be used
anyway (an evaluation decision, a recalibration run): ``served_model_identity(model, upstream=False)``
returns the base ``/v1/models`` identity without ever completing it, for read-only status paths
(``/v1/metrics`` runs on every page load and must not start models just to render a calibration badge).
Fetched once per model per TTL; a server without the pass-through (plain llama-server, which already
reports ``meta``) just keeps the base identity. ``COMPOGEN_MODEL_IDENTITY_UPSTREAM=0`` turns the
pass-through off everywhere.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

logger = logging.getLogger(__name__)

IDENTITY_FIELDS = ("served_model", "file", "quantization", "n_params", "size_bytes", "n_embd", "n_vocab", "n_ctx_train")
_META_FIELDS = {"n_params": "n_params", "size": "size_bytes", "n_embd": "n_embd", "n_vocab": "n_vocab",
                "n_ctx_train": "n_ctx_train"}
_FILE_KEYS = ("file", "filename", "model_path", "path")
UPSTREAM_ENV = "COMPOGEN_MODEL_IDENTITY_UPSTREAM"
UPSTREAM_TIMEOUT_SECONDS = 120.0  # may include loading the model
_QUANT_RE = re.compile(r"(?<![A-Za-z0-9])(I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32|MXFP4)(?![A-Za-z0-9])", re.IGNORECASE)


def _basename(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return re.split(r"[\\/]", value.strip())[-1] or None


def _quantization(*candidates: str | None) -> str | None:
    for text in candidates:
        if text:
            match = _QUANT_RE.search(text)
            if match:
                return match.group(1).upper()
    return None


def identity_from_models_entry(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """The identity of a ``/v1/models`` ``data`` entry (None when it has no usable field)."""
    identity: dict[str, Any] = {}
    served = entry.get("id")
    if isinstance(served, str) and served:
        identity["served_model"] = served
    meta = entry.get("meta") if isinstance(entry.get("meta"), Mapping) else {}
    file = next((_basename(src.get(k)) for src in (entry, meta) for k in _FILE_KEYS if _basename(src.get(k))), None)
    if file:
        identity["file"] = file
    quant = meta.get("quantization") or entry.get("quantization") or meta.get("ftype")
    quant = quant if isinstance(quant, str) and quant else _quantization(file, served if file is None else None)
    if quant:
        identity["quantization"] = str(quant).upper()
    for key, name in _META_FIELDS.items():
        value = meta.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            identity[name] = value
    return identity or None


def compare_identities(recorded: Mapping[str, Any] | None, current: Mapping[str, Any] | None) -> str | None:
    """A reason string when the identities differ on a field both know; None if equal or inconclusive."""
    if not recorded or not current:
        return None
    diffs = [
        f"{key}: {recorded[key]!r} -> {current[key]!r}"
        for key in IDENTITY_FIELDS
        if recorded.get(key) is not None and current.get(key) is not None and recorded[key] != current[key]
    ]
    return ("served model changed (" + "; ".join(diffs) + ")") if diffs else None


class ServedIdentityProvider:
    """Identities of the models served by the llama.cpp endpoint, fetched from ``/v1/models`` with a TTL.

    Failures (endpoint not configured / unreachable) give None for every model (identity unknown) and are
    cached for ``failure_ttl`` seconds. Messages never contain the endpoint URL.
    """

    def __init__(
        self,
        fetch: Callable[[], list[Mapping[str, Any]]] | None = None,
        *,
        ttl: float = 300.0,
        failure_ttl: float = 60.0,
        details: Callable[[str], Mapping[str, Any] | None] | None = None,
    ) -> None:
        self._fetch = fetch or _fetch_from_env
        self._details = details if details is not None else (_fetch_upstream_from_env if fetch is None else None)
        self._ttl = ttl
        self._failure_ttl = failure_ttl
        self._lock = threading.Lock()
        self._identities: dict[str, dict[str, Any]] | None = None
        self._expires = 0.0
        self._details_lock = threading.Lock()
        self._details_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def identities(self) -> dict[str, dict[str, Any]] | None:
        with self._lock:
            if time.monotonic() < self._expires:
                return self._identities
            try:
                entries = self._fetch()
                self._identities = {
                    e["id"]: ident for e in entries
                    if isinstance(e.get("id"), str) and (ident := identity_from_models_entry(e))
                }
                self._expires = time.monotonic() + self._ttl
            except Exception as exc:  # noqa: BLE001 - unknown identity, not an error
                logger.info("Served model identities unavailable (%s).", type(exc).__name__)
                self._identities = None
                self._expires = time.monotonic() + self._failure_ttl
            return self._identities

    def __call__(self, model: str | None, *, upstream: bool = True) -> dict[str, Any] | None:
        if not model:
            return None
        identities = self.identities()
        identity = None if identities is None else identities.get(model)
        # ``upstream=False``: base identity only — never completes it through the model's server,
        # because that request starts the model if it isn't loaded.
        if identity is None or not upstream or "file" in identity or self._details is None:
            return identity
        merged = dict(identity)
        for key, value in self._model_details(model).items():
            merged.setdefault(key, value)  # the base entry wins (served_model stays the served id)
        return merged

    def _model_details(self, model: str) -> dict[str, Any]:
        """Identity fields from the model's own server (cached per model; {} when unavailable)."""
        with self._details_lock:
            cached = self._details_cache.get(model)
            if cached is not None and time.monotonic() < cached[0]:
                return cached[1]
            try:
                details = dict(self._details(model) or {})  # type: ignore[misc]
                expires = self._ttl
            except Exception as exc:  # noqa: BLE001 - e.g. no llama-swap pass-through: base identity only
                logger.info("Model details unavailable for %s (%s).", model, type(exc).__name__)
                details, expires = {}, self._failure_ttl
            details.pop("served_model", None)
            self._details_cache[model] = (time.monotonic() + expires, details)
            return details


def _fetch_from_env() -> list[Mapping[str, Any]]:
    from uml_generator.domains.capabilities import fetch_endpoint_models
    from uml_generator.env import LLAMA_CPP_API_KEY_VARIABLE, LLAMA_CPP_BASE_URL_VARIABLE

    base_url = os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
    if not base_url:
        raise RuntimeError(f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set")
    return fetch_endpoint_models(base_url, os.environ.get(LLAMA_CPP_API_KEY_VARIABLE) or None)


def _fetch_upstream_from_env(model: str) -> dict[str, Any] | None:
    """Identity fields of ``model`` from its llama-server through llama-swap's ``/upstream/<model>/`` routes."""
    from urllib.parse import quote

    import requests

    from uml_generator.env import LLAMA_CPP_API_KEY_VARIABLE, LLAMA_CPP_BASE_URL_VARIABLE, normalize_openai_base_url

    if os.environ.get(UPSTREAM_ENV, "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    base_url = os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
    if not base_url:
        return None
    root = normalize_openai_base_url(base_url).removesuffix("/v1")
    upstream = f"{root}/upstream/{quote(model, safe='')}"
    key = os.environ.get(LLAMA_CPP_API_KEY_VARIABLE)
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    def get(path: str) -> Mapping[str, Any] | None:
        try:
            response = requests.get(f"{upstream}{path}", headers=headers, timeout=UPSTREAM_TIMEOUT_SECONDS)
        except Exception as exc:  # noqa: BLE001 - network errors carry the URL; report the type only
            raise RuntimeError(f"model details failed: {type(exc).__name__}") from None
        if response.status_code != 200:
            return None
        try:
            payload = response.json()
        except ValueError:
            return None
        return payload if isinstance(payload, Mapping) else None

    identity: dict[str, Any] = {}
    models = get("/v1/models")
    data = models.get("data") if models else None
    if isinstance(data, list) and data and isinstance(data[0], Mapping):
        identity.update(identity_from_models_entry(data[0]) or {})
    props = get("/props")
    file = _basename(props.get("model_path")) if props else None
    if file:
        identity["file"] = file
        identity.setdefault("quantization", _quantization(file))
    identity.pop("served_model", None)  # the upstream id (e.g. a Hugging Face repo) is not the served name
    return {k: v for k, v in identity.items() if v is not None} or None


_provider: ServedIdentityProvider | None = None


def served_model_identity(model: str | None, *, upstream: bool = True) -> dict[str, Any] | None:
    """The identity of a llama.cpp model as served now (process-wide cached provider), or None.

    ``upstream=False`` never completes the identity through the model's own server (which would start
    the model if it isn't loaded) — for read-only status paths; see the module docstring.
    """
    global _provider
    if _provider is None:
        _provider = ServedIdentityProvider()
    return _provider(model, upstream=upstream)
