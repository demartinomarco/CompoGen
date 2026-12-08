"""Live capability and limits probing of the served models, with write-back to the overlay.

The catalog (:mod:`uml_generator.domains.capabilities`) discovers which models an endpoint serves, but a
discovered model without an exact ``models.json`` entry only gets conservative, ``unverified`` flags.
This module closes that gap: it asks each model what it can actually do -- chat, system prompts, tool
calls, thinking (and whether ``chat_template_kwargs.enable_thinking`` controls it), grammar-constrained
decoding, the raw text-completion format, embeddings -- plus the limits the endpoint metadata reports
(``context_length`` / ``meta.n_ctx``), and writes the observed values back into the overlay so the next
catalog build serves them as verified.

Ways to run it:

- **At startup** (opt-in): ``COMPOGEN_MODEL_PROBE=on`` probes the models whose information is missing
  (``unverified`` catalog entries) in a daemon thread once the API is up; ``=all`` re-probes every local
  model, verified ones included. It never blocks or breaks startup. Failed probes are retried at most
  once per ``FAILED_PROBE_RETRY_SECONDS`` (automatic runs only).
- **From the command line**: ``uml-probe-models`` (``backend/src/uml_generator/tools/probe_model_capabilities``),
  to update the overlay deliberately -- and commit it. ``--models`` forces specific ids (ignoring the
  verified flag and the cooldown), ``--dry-run`` reports without writing.

Probe outcomes and how they are written back (``apply_results``):

- ``verified``: the model answered; the observed flags replace the conservative ones
  (``unverified: false``) and a ``probe`` block records when, how and with what observations.
  Fields whose probe was inconclusive (network error mid-probe) are left untouched.
- ``load_failed`` / ``unreachable``: the endpoint could not serve the model (VRAM busy, crash, network).
  Capabilities are *not* touched -- they stay unknown. An entry is created (conservative flags plus the
  ``probe`` block) only to record the attempt, so the retry cooldown survives restarts.
- ``not_chat``: the endpoint answers 404 for this id: it is not an OpenAI chat model (e.g. a forced
  aligner). The id is added to ``discovery.exclude_patterns`` (and any exact entry removed), so it
  leaves the catalog.

Warning: probing loads models into VRAM one at a time -- llama-swap evicts whatever is loaded, so this
is disruptive while the endpoint is busy and slow for large models. Already-loaded models are probed
first; run the probe when the endpoint is idle.

This module never imports inference code; HTTP goes through ``requests`` (like the catalog).
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from uml_generator.domains import capabilities
from uml_generator.domains.capabilities import ModelCapabilities, ModelCatalog
from uml_generator.domains.models import ModelHost
from uml_generator.env import (
    LLAMA_CPP_API_KEY_VARIABLE,
    LLAMA_CPP_BASE_URL_VARIABLE,
    normalize_openai_base_url,
)

logger = logging.getLogger(__name__)

MODEL_PROBE_ENV = "COMPOGEN_MODEL_PROBE"
"""Set to ``on`` to probe models with missing information at startup, ``all`` to re-probe every local
model. Anything else (the default) leaves the probe off."""

PROBE_MODE_ON = "on"
PROBE_MODE_ALL = "all"
_ON_VALUES = frozenset({"1", "true", "on", "yes"})
_ALL_VALUES = frozenset({"all", "force"})

PROBE_TIMEOUT_SECONDS = 300.0
"""Per-request timeout: the first request of a model includes its (potentially slow) load."""

FAILED_PROBE_RETRY_SECONDS = 24 * 3600.0
"""Cooldown before an automatic run retries a ``load_failed`` / ``unreachable`` probe."""

# --- probe payloads: small, deterministic, cheap for a reasoning model -------------------------------

CHAT_PROBE_PROMPT = "Reply with exactly: ok"
SYSTEM_PROBE_TOKEN = "ZebrafishOk"
SYSTEM_PROBE_MESSAGES = [
    {"role": "system", "content": f"You must answer with exactly the word: {SYSTEM_PROBE_TOKEN}"},
    {"role": "user", "content": "Repeat after me."},
]
THINKING_PROBE_MESSAGES = [
    {"role": "user", "content": "Why is the sky blue? One short sentence."}
]
TOOLS_PROBE_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get the current weather for a city.",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    },
}
TOOLS_PROBE_MESSAGES = [
    {"role": "user", "content": "What is the weather in Paris right now? Use the tool."}
]
GRAMMAR_PROBE = 'root ::= "ok"'
EMBEDDING_PROBE_INPUT = "hello"
TEXT_PROBE_PROMPT = "The capital of France is"
PROBE_TOKENS = 512
"""Token budget of the chat probes: big enough that a model's reasoning cannot exhaust it (a 64-token
budget made reasoning-heavy models answer with an empty completion, which read as a broken feature)."""

_GROUP_RE = re.compile(r"[a-z]+")


# --------------------------------------------------------------------------------------------------
# Results
# --------------------------------------------------------------------------------------------------


class ProbeStatus(str, Enum):
    """Outcome of probing one model."""

    VERIFIED = "verified"
    """The model answered; ``observed`` carries the tested capabilities."""
    LOAD_FAILED = "load_failed"
    """The endpoint could not serve the model (HTTP 5xx/4xx: VRAM busy, crash, bad request)."""
    UNREACHABLE = "unreachable"
    """The endpoint could not be reached (network error, timeout)."""
    NOT_CHAT = "not_chat"
    """The endpoint answers 404 for this id: not an OpenAI chat model (e.g. a forced aligner)."""


@dataclass
class ProbeResult:
    """What one probe observed. ``observed`` keys: ``system``, ``tools``, ``thinking``
    (``toggle`` / ``always`` / ``none``), ``gcd``, ``text_format`` (chat models) or ``embedding_dims``
    (embedding models); a missing/None key means the probe was inconclusive."""

    model: str
    status: ProbeStatus
    probed_at: str
    served_by: str | None = None
    context_size: int | None = None
    embedding: bool = False
    error: str | None = None
    observed: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProbeReport:
    """Summary of one ``probe_and_update`` run."""

    results: list[ProbeResult] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    """``(model, reason)`` of the models not probed (verified, cooldown, API host, ...)."""
    excluded: list[str] = field(default_factory=list)
    """Ids added to ``discovery.exclude_patterns`` (``not_chat`` results)."""
    written: bool = False
    path: Path | None = None
    error: str | None = None
    """Run-level error (endpoint not configured, discovery failed, write failed); results may be empty."""


# --------------------------------------------------------------------------------------------------
# Probing one model
# --------------------------------------------------------------------------------------------------


def _derive_group(model_id: str) -> str:
    """Mirror of ``capabilities._derive_group`` (kept local: the catalog's is private)."""
    match = _GROUP_RE.match(model_id.lower())
    return match.group(0) if match else "other"


def _http_error(status: int, body: Any) -> str:
    """A short, secret-free description of an HTTP failure (the response body's error message)."""
    text = ""
    if isinstance(body, Mapping):
        error = body.get("error")
        if isinstance(error, Mapping):
            text = str(error.get("message") or "")
        text = text or str(body.get("message") or body.get("detail") or "")
    elif body is not None:
        text = str(body)
    text = " ".join(text.split())[:160]
    return f"HTTP {status}" + (f": {text}" if text else "")


def _message(body: Any) -> Mapping[str, Any]:
    choices = body.get("choices") if isinstance(body, Mapping) else None
    first = choices[0] if isinstance(choices, list) and choices else {}
    message = first.get("message") if isinstance(first, Mapping) else {}
    return message if isinstance(message, Mapping) else {}


def _finish_reason(body: Any) -> str | None:
    choices = body.get("choices") if isinstance(body, Mapping) else None
    first = choices[0] if isinstance(choices, list) and choices else {}
    return first.get("finish_reason") if isinstance(first, Mapping) else None


def probe_model(
    model: str,
    *,
    base_url: str,
    api_key: str | None = None,
    embedding: bool = False,
    context_size: int | None = None,
    session: Any = None,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    now: datetime | None = None,
) -> ProbeResult:
    """Probe one model against the endpoint and classify the outcome (see ``ProbeStatus``).

    The chat path sends the same wire format as the inference client (``grammar``,
    ``chat_template_kwargs``, ``tools`` in the request body). A sub-probe that fails mid-way leaves its
    observation inconclusive (None); only the first (minimal) chat request decides the overall status.

    Args:
        model: The model id the endpoint routes on.
        base_url: ``LLAMA_CPP_BASE_URL`` (server root or API root).
        api_key: Bearer token, if the endpoint requires one.
        embedding: Probe ``/v1/embeddings`` instead of the chat path.
        context_size: Limit reported by the endpoint metadata (persisted as is).
        session: ``requests``-like module/object with ``post`` (tests inject a fake).
        timeout: Per-request timeout in seconds (the first request includes the model load).
        now: Timestamp of the probe (tests inject a fixed clock).
    """
    import requests

    http = session if session is not None else requests
    base = normalize_openai_base_url(base_url)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    probed_at = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    result = ProbeResult(
        model=model,
        status=ProbeStatus.UNREACHABLE,
        probed_at=probed_at,
        context_size=context_size,
        embedding=embedding,
    )

    def post(path: str, payload: Mapping[str, Any]) -> tuple[int, Any, str | None]:
        """``(status, body, error)``; status 0 and an error name mean network/timeout."""
        try:
            response = http.post(f"{base}{path}", json=dict(payload), headers=headers,
                                 timeout=(10.0, timeout))
        except Exception as exc:  # noqa: BLE001 - any transport failure is "unreachable"
            return 0, None, type(exc).__name__
        try:
            body = response.json()
        except Exception:  # noqa: BLE001 - non-JSON error pages
            body = None
        return response.status_code, body, None

    def failure(status: int, body: Any, error: str | None) -> ProbeStatus:
        result.error = error or _http_error(status, body)
        if error is not None:
            return ProbeStatus.UNREACHABLE
        if status == 404:
            return ProbeStatus.NOT_CHAT
        return ProbeStatus.LOAD_FAILED

    if embedding:
        status, body, error = post("/embeddings", {"model": model, "input": EMBEDDING_PROBE_INPUT})
        if error is not None or status != 200:
            result.status = failure(status, body, error)
            return result
        data = body.get("data") if isinstance(body, Mapping) else None
        vector = data[0].get("embedding") if isinstance(data, list) and data else None
        if isinstance(vector, list) and vector:
            result.status = ProbeStatus.VERIFIED
            result.served_by = body.get("model") if isinstance(body, Mapping) else None
            result.observed = {"embedding_dims": len(vector)}
        else:
            result.status = ProbeStatus.LOAD_FAILED
            result.error = "the embeddings response carries no vector"
        return result

    # --- chat path: the minimal request decides whether the model can be served at all ----------------
    status, body, error = post("/chat/completions", {
        "model": model,
        "messages": [{"role": "user", "content": CHAT_PROBE_PROMPT}],
        "max_tokens": PROBE_TOKENS,
        "temperature": 0,
        "stream": False,
    })
    if error is not None or status != 200:
        result.status = failure(status, body, error)
        return result
    result.status = ProbeStatus.VERIFIED
    result.served_by = body.get("model") if isinstance(body, Mapping) else None

    observed: dict[str, Any] = {}
    result.observed = observed

    def probe_chat(extra: Mapping[str, Any], messages: Sequence[Mapping[str, Any]]) -> tuple[int, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": list(messages),
            "max_tokens": PROBE_TOKENS,
            "temperature": 0,
            "stream": False,
            **extra,
        }
        try:
            status, body, _error = post("/chat/completions", payload)
            return status, body
        except Exception:  # noqa: BLE001 - a broken sub-probe must not lose the verified result
            return 0, None

    # System prompt: accepted *and* followed.
    try:
        status, body = probe_chat({}, SYSTEM_PROBE_MESSAGES)
        if status == 200:
            content = _message(body).get("content")
            observed["system"] = bool(content) and SYSTEM_PROBE_TOKEN.lower() in str(content).lower()
    except Exception:  # noqa: BLE001
        pass

    # Tools: a tool call is actually emitted (llama-server parses it into message.tool_calls).
    try:
        status, body = probe_chat({"tools": [TOOLS_PROBE_TOOL], "tool_choice": "auto",
                                   "parse_tool_calls": True}, TOOLS_PROBE_MESSAGES)
        if status == 200:
            observed["tools"] = bool(_message(body).get("tool_calls"))
    except Exception:  # noqa: BLE001
        pass

    # Thinking: is reasoning produced, and does chat_template_kwargs.enable_thinking control it?
    try:
        on_status, on_body = probe_chat(
            {"chat_template_kwargs": {"enable_thinking": True, "preserve_thinking": True}},
            THINKING_PROBE_MESSAGES,
        )
        off_status, off_body = probe_chat(
            {"chat_template_kwargs": {"enable_thinking": False, "preserve_thinking": False}},
            THINKING_PROBE_MESSAGES,
        )
        if on_status == 200 and off_status == 200:
            on = len(str(_message(on_body).get("reasoning_content") or "")) > 0
            off = len(str(_message(off_body).get("reasoning_content") or "")) > 0
            if on and not off:
                observed["thinking"] = "toggle"
            elif on and off:
                observed["thinking"] = "always"  # the flag does not suppress reasoning
            elif not on and not off:
                observed["thinking"] = "none"
            # off-only reasoning is an anomaly: leave the observation inconclusive.
    except Exception:  # noqa: BLE001
        pass

    # Grammar-constrained decoding: with thinking off (the clean signal) and with the template default
    # (what the app sends when thinking is not toggled). A 500 ("...peg-native format") or a completion
    # that is not exactly "ok" on both paths means GCD does not work for this model.
    try:
        off_status, off_body = probe_chat(
            {"grammar": GRAMMAR_PROBE,
             "chat_template_kwargs": {"enable_thinking": False, "preserve_thinking": False}},
            [{"role": "user", "content": "Say anything you like."}],
        )
        on_status, on_body = probe_chat(
            {"grammar": GRAMMAR_PROBE}, [{"role": "user", "content": "Say anything you like."}]
        )
        off_ok = off_status == 200 and str(_message(off_body).get("content") or "").strip() == "ok"
        on_ok = on_status == 200 and str(_message(on_body).get("content") or "").strip() == "ok"
        observed["gcd_off"] = "ok" if off_ok else _http_error(off_status, off_body) if off_status else "error"
        observed["gcd_on"] = "ok" if on_ok else _http_error(on_status, on_body) if on_status else "error"
        # A 5xx ("...peg-native format") is conclusive evidence against GCD; only a transport
        # failure (status 0) on both paths leaves the question open.
        conclusive = off_status != 0 or on_status != 0
        if off_ok or on_ok:
            observed["gcd"] = True
        elif conclusive:
            observed["gcd"] = False
    except Exception:  # noqa: BLE001
        pass

    # Raw text-completion format (/v1/completions): protocol-level check only (the output of a
    # chat-tuned model without its template is degenerate by nature).
    try:
        status, body, error = post("/completions", {
            "model": model,
            "prompt": TEXT_PROBE_PROMPT,
            "max_tokens": 8,
            "temperature": 0,
            "stream": False,
        })
        if status == 200 and not error:
            choices = body.get("choices") if isinstance(body, Mapping) else None
            text = choices[0].get("text") if isinstance(choices, list) and choices else None
            observed["text_format"] = bool(text and str(text).strip())
    except Exception:  # noqa: BLE001
        pass

    return result


# --------------------------------------------------------------------------------------------------
# Selecting the models to probe
# --------------------------------------------------------------------------------------------------


def probe_mode(environ: Mapping[str, str] | None = None) -> str | None:
    """The configured probe mode from ``COMPOGEN_MODEL_PROBE`` (None = off, the default)."""
    value = (environ if environ is not None else os.environ).get(MODEL_PROBE_ENV, "").strip().lower()
    if value in _ON_VALUES:
        return PROBE_MODE_ON
    if value in _ALL_VALUES:
        return PROBE_MODE_ALL
    return None


def _overlay_probe_metadata(raw: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The ``probe`` block of every exact overlay entry, by model id."""
    out: dict[str, dict[str, Any]] = {}
    models = raw.get("models")
    if isinstance(models, list):
        for entry in models:
            if isinstance(entry, dict) and isinstance(entry.get("model"), str):
                probe = entry.get("probe")
                if isinstance(probe, dict):
                    out[entry["model"]] = probe
    return out


def _age_seconds(at: Any, now: datetime) -> float | None:
    if not isinstance(at, str):
        return None
    try:
        moment = datetime.fromisoformat(at)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (now - moment).total_seconds()


def _utcnow(now: datetime | None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _meta_is_loaded(meta: Any) -> bool:
    return isinstance(meta, Mapping) and isinstance(meta.get("status"), Mapping) \
        and meta["status"].get("value") == "loaded"


def select_targets(
    catalog: ModelCatalog,
    raw_overlay: Mapping[str, Any],
    *,
    mode: str = PROBE_MODE_ON,
    only: Sequence[str] | None = None,
    metas: Mapping[str, Any] | None = None,
    now: datetime | None = None,
) -> tuple[list[ModelCapabilities], list[tuple[str, str]]]:
    """The catalog models to probe, and the ones skipped (with the reason).

    API model hosts (OpenAI, Gemini, Mistral) are never probed (they cost money). Automatic runs skip
    verified models (``mode != all``), models probed ``not_chat`` before, and ``load_failed`` /
    ``unreachable`` models within the retry cooldown. ``only`` (an explicit model list) forces the
    probe of the given ids regardless. Loaded models come first: probing an unloaded model evicts it.
    """
    now = _utcnow(now)
    probe_meta = _overlay_probe_metadata(raw_overlay)
    only_set = set(only) if only is not None else None
    targets: list[ModelCapabilities] = []
    skipped: list[tuple[str, str]] = []
    for model in catalog.models:
        if model.model_host != ModelHost.LLAMACPP:
            if only_set is not None and model.model in only_set:
                skipped.append((model.model, "API model hosts are not probed"))
            continue
        if only_set is not None:
            if model.model not in only_set:
                continue
        elif mode != PROBE_MODE_ALL:
            if not model.unverified:
                skipped.append((model.model, "already verified"))
                continue
        meta = probe_meta.get(model.model)
        if only_set is None and meta is not None:
            status = meta.get("status")
            if status == ProbeStatus.NOT_CHAT.value:
                skipped.append((model.model, "not a chat model (previous probe)"))
                continue
            if status in (ProbeStatus.LOAD_FAILED.value, ProbeStatus.UNREACHABLE.value):
                age = _age_seconds(meta.get("at"), now)
                if age is not None and age < FAILED_PROBE_RETRY_SECONDS:
                    hours = max(1, int(age // 3600))
                    skipped.append((model.model, f"probe {status} {hours}h ago; retrying later"))
                    continue
        targets.append(model)
    if only_set is not None:
        known = {model.model for model in catalog.models}
        for model_id in only_set:
            if model_id not in known:
                skipped.append((model_id, "not in the catalog (endpoint does not serve it?)"))
    if metas:
        targets.sort(key=lambda model: 0 if _meta_is_loaded(metas.get(model.model)) else 1)
    return targets, skipped


# --------------------------------------------------------------------------------------------------
# Writing the results back into the overlay
# --------------------------------------------------------------------------------------------------


def _probe_block(result: ProbeResult) -> dict[str, Any]:
    block: dict[str, Any] = {"status": result.status.value, "at": result.probed_at}
    if result.served_by:
        block["served_by"] = result.served_by
    if result.error:
        block["error"] = result.error[:200]
    observed = {key: value for key, value in result.observed.items() if value is not None}
    if observed:
        block["observed"] = observed
    return block


def _new_entry(result: ProbeResult, catalog: ModelCatalog | None) -> dict[str, Any]:
    """A fresh overlay entry. Verified results get the observed flags (``_apply_verified`` fills them
    in); failures get the same conservative flags the catalog gives an unknown discovered model --
    an exact entry without them would default to the less conservative ``["chat", "text"]``."""
    known = catalog.find(ModelHost.LLAMACPP, result.model) if catalog is not None else None
    entry: dict[str, Any] = {
        "model": result.model,
        "group": known.group if known is not None else _derive_group(result.model),
        "name": known.name if known is not None else result.model,
    }
    if result.embedding:
        entry["embedding"] = True
    else:
        entry.update({
            "supports_system_prompt": True,
            "supports_thinking": False,
            "supports_tools": False,
            "supports_gcd": True,
            "prompt_formats": ["chat"],
        })
    entry["unverified"] = True
    if result.context_size:
        entry["context_size"] = result.context_size
    return entry


def _apply_verified(entry: dict[str, Any], result: ProbeResult) -> None:
    observed = result.observed
    if result.embedding:
        entry["embedding"] = True
        entry["prompt_formats"] = []
    else:
        text_format = observed.get("text_format")
        if text_format is not None:
            entry["prompt_formats"] = ["chat", "text"] if text_format else ["chat"]
        entry.setdefault("prompt_formats", ["chat"])
        for key, name in (("supports_system_prompt", "system"), ("supports_tools", "tools"),
                          ("supports_gcd", "gcd")):
            value = observed.get(name)
            if value is not None:
                entry[key] = bool(value)
        thinking = observed.get("thinking")
        if thinking in ("toggle", "always"):
            entry["supports_thinking"] = True
        elif thinking == "none":
            entry["supports_thinking"] = False
    entry["unverified"] = False
    if result.context_size:
        entry["context_size"] = result.context_size


def apply_results(
    raw: Mapping[str, Any],
    results: Sequence[ProbeResult],
    *,
    catalog: ModelCatalog | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Merge probe results into the raw overlay; returns ``(new_overlay, excluded_ids)``.

    Pure function: the input is deep-copied, every other entry, key (``$comment`` included) and the
    document order are preserved. Curated fields (``name``, ``notes``, ``thinking_off_alias``) are
    never rewritten. Failures only add/refresh the ``probe`` block (and a conservative entry when the
    model had none); ``not_chat`` adds the id to ``discovery.exclude_patterns`` and removes an exact
    entry.
    """
    new = copy.deepcopy(dict(raw))
    models = new.get("models")
    if not isinstance(models, list):
        models = new["models"] = []
    index = {
        entry["model"]: entry for entry in models
        if isinstance(entry, dict) and isinstance(entry.get("model"), str)
    }
    excluded: list[str] = []
    for result in results:
        entry = index.get(result.model)
        if result.status == ProbeStatus.NOT_CHAT:
            if entry is not None:
                models.remove(entry)
                del index[result.model]
            discovery = new.get("discovery")
            if not isinstance(discovery, dict):
                discovery = new["discovery"] = {}
            patterns = discovery.get("exclude_patterns")
            if not isinstance(patterns, list):
                patterns = discovery["exclude_patterns"] = []
            if result.model not in patterns:
                patterns.append(result.model)
                excluded.append(result.model)
            logger.warning("Model %r is not an OpenAI chat model (HTTP 404); excluding it.", result.model)
            continue
        if entry is None:
            entry = _new_entry(result, catalog)
            models.append(entry)
            index[result.model] = entry
        if result.status == ProbeStatus.VERIFIED:
            _apply_verified(entry, result)
        # Failures keep every capability field as it is: unknown stays unknown.
        entry["probe"] = _probe_block(result)
    return new, excluded


_OVERLAY_WIDTH = 80
"""Prettier's default print width. The overlay is prettier-formatted and the writer below keeps
that style, so probe updates produce minimal diffs (short scalar arrays stay inline)."""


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
# Running the probe
# --------------------------------------------------------------------------------------------------


def probe_and_update(
    *,
    environ: Mapping[str, str] | None = None,
    path: Path | str | None = None,
    mode: str | None = None,
    only: Sequence[str] | None = None,
    dry_run: bool = False,
    session: Any = None,
    fetcher: Any = None,
    timeout: float = PROBE_TIMEOUT_SECONDS,
    now: datetime | None = None,
) -> ProbeReport:
    """Discover the endpoint's models, probe the selected ones and write the results into the overlay.

    Args:
        environ: Environment mapping (default ``os.environ``; needs ``LLAMA_CPP_BASE_URL``).
        path: The overlay file to update (default: ``capabilities.default_models_path()``).
        mode: ``on`` (missing information only) or ``all``; default: ``COMPOGEN_MODEL_PROBE``, else ``on``.
        only: Probe exactly these model ids (forced: ignores verified flags and the cooldown).
        dry_run: Probe and report, do not write.
        session: ``requests``-like object for the probes (tests).
        fetcher: ``fetch(base_url, api_key)`` returning the ``/v1/models`` entries (tests).
        timeout: Per-request timeout in seconds.
        now: Fixed timestamp for ``probed_at`` and the cooldown (tests).
    """
    environ = os.environ if environ is None else environ
    path = Path(path) if path is not None else capabilities.default_models_path()
    mode = mode or probe_mode(environ) or PROBE_MODE_ON
    now = _utcnow(now)
    report = ProbeReport(path=path)

    base_url = environ.get(LLAMA_CPP_BASE_URL_VARIABLE)
    if not base_url:
        report.error = f"{LLAMA_CPP_BASE_URL_VARIABLE} is not set; nothing to probe."
        return report
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        overlay = capabilities.parse_overlay(raw)
    except (OSError, ValueError) as exc:  # JSONDecodeError and pydantic's ValidationError are ValueErrors
        report.error = f"the overlay file could not be read: {exc}"
        return report

    fetch = fetcher or capabilities.fetch_endpoint_models
    try:
        discovered = fetch(base_url, environ.get(LLAMA_CPP_API_KEY_VARIABLE) or None)
    except Exception as exc:  # noqa: BLE001 - mirror discover_catalog: never leak the URL/key
        text = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        report.error = f"model discovery failed ({text}); nothing to probe."
        return report
    metas = {
        meta["id"]: meta for meta in discovered
        if isinstance(meta, dict) and isinstance(meta.get("id"), str)
    }
    try:
        catalog = capabilities.build_catalog(overlay, discovered, environ=environ)
    except Exception as exc:  # noqa: BLE001 - an entry the overlay cannot turn into a model
        report.error = f"the catalog could not be built ({type(exc).__name__}); nothing to probe."
        return report

    targets, skipped = select_targets(catalog, raw, mode=mode, only=only, metas=metas, now=now)
    report.skipped = skipped
    api_key = environ.get(LLAMA_CPP_API_KEY_VARIABLE) or None
    for target in targets:
        logger.info("Probing %s (%s) ...", target.model, "embeddings" if target.embedding else "chat")
        try:
            result = probe_model(
                target.model,
                base_url=base_url,
                api_key=api_key,
                embedding=target.embedding,
                context_size=target.context_size,
                session=session,
                timeout=timeout,
                now=now,
            )
        except Exception as exc:  # noqa: BLE001 - probe_model classifies its own HTTP; stay defensive
            result = ProbeResult(
                model=target.model,
                status=ProbeStatus.UNREACHABLE,
                probed_at=now.isoformat(timespec="seconds"),
                error=f"probe crashed: {type(exc).__name__}",
            )
        report.results.append(result)
        logger.info("%s: %s%s", target.model, result.status.value,
                    f" ({result.error})" if result.error else "")

    if not report.results:
        return report
    new_raw, excluded = apply_results(raw, report.results, catalog=catalog)
    report.excluded = excluded
    if dry_run:
        logger.info("Dry run: %d result(s) not written to %s.", len(report.results), path)
        return report
    try:
        write_overlay(path, new_raw)
        report.written = True
    except OSError as exc:
        report.error = f"probing finished but {path} could not be written ({type(exc).__name__})."
        logger.error("%s", report.error)
    return report


# --------------------------------------------------------------------------------------------------
# Startup hook (opt-in)
# --------------------------------------------------------------------------------------------------

_probe_thread: threading.Thread | None = None
_probe_thread_lock = threading.Lock()


def _probe_quietly(mode: str) -> None:
    try:
        report = probe_and_update(mode=mode)
        if report.error:
            logger.warning("Capability probe: %s", report.error)
        logger.info(
            "Capability probe finished: %d probed (%d verified), %d skipped, %d excluded, written=%s.",
            len(report.results),
            sum(1 for r in report.results if r.status == ProbeStatus.VERIFIED),
            len(report.skipped),
            len(report.excluded),
            report.written,
        )
    except Exception:  # noqa: BLE001 - the probe must never take the API down
        logger.exception("Background capability probe failed.")


def start_background_probe(*, environ: Mapping[str, str] | None = None) -> threading.Thread | None:
    """Start the startup probe thread when ``COMPOGEN_MODEL_PROBE`` asks for it (None when off/busy).

    Called from the API lifespan; safe to call repeatedly. The thread is a daemon and swallows its own
    errors -- probing loads models into VRAM, so it must never interfere with serving.
    """
    global _probe_thread
    mode = probe_mode(environ)
    if mode is None:
        return None
    with _probe_thread_lock:
        if _probe_thread is not None and _probe_thread.is_alive():
            return None
        _probe_thread = threading.Thread(target=_probe_quietly, args=(mode,), daemon=True,
                                         name="model-capability-probe")
        _probe_thread.start()
        logger.info("Model capability probe started (mode=%s, %s).", mode, MODEL_PROBE_ENV)
        return _probe_thread
