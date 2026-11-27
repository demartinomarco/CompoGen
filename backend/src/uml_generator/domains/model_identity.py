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
    ) -> None:
        self._fetch = fetch or _fetch_from_env
        self._ttl = ttl
        self._failure_ttl = failure_ttl
        self._lock = threading.Lock()
        self._identities: dict[str, dict[str, Any]] | None = None
        self._expires = 0.0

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

    def __call__(self, model: str | None) -> dict[str, Any] | None:
        if not model:
            return None
        identities = self.identities()
        return None if identities is None else identities.get(model)


def _fetch_from_env() -> list[Mapping[str, Any]]:
    from uml_generator.domains.capabilities import fetch_endpoint_models
    from uml_generator.env import LLAMA_CPP_API_KEY_VARIABLE, LLAMA_CPP_BASE_URL_VARIABLE

    base_url = os.environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
    if not base_url:
        raise RuntimeError(f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set")
    return fetch_endpoint_models(base_url, os.environ.get(LLAMA_CPP_API_KEY_VARIABLE) or None)


_provider: ServedIdentityProvider | None = None


def served_model_identity(model: str | None) -> dict[str, Any] | None:
    """The identity of a llama.cpp model as served now (process-wide cached provider), or None."""
    global _provider
    if _provider is None:
        _provider = ServedIdentityProvider()
    return _provider(model)
