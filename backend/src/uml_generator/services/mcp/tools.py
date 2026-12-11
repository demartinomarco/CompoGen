"""MCP tool implementations (PLAN M4): thin, compact adapters over the search and evaluation services.

Every tool takes the LLM-visible arguments plus the ``AgentHiddenContext`` (from the request ``_meta``,
see ``domains/contracts/agent.py``) and returns a compact, LLM-friendly dict (long fields truncated,
scores rounded) that the UI can also render (``kind`` = ``search_results`` / ``evaluation`` / ``metrics``).

Leak prevention is enforced here, whatever the caller sends: the hidden ``exclude_item_ids`` are passed
to the search service **and** filtered out of its results. ``evaluate_diagram`` takes no dataset reference
at all: extrinsic metrics compare only against the user's reference diagram from the hidden context. Handled failures return ``{"ok": false, "error": ...}`` (redacted).

Services: ``SEARCH_SERVICE_URL``, ``EVALUATION_SERVICE_URL`` (``MCP_EVALUATION_TIMEOUT_SECONDS``,
default 180 s; graph similarity with a reference is slow, see docs/m3_evaluation.md).
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any

import httpx

from uml_generator.domains.contracts.agent import AgentHiddenContext
from uml_generator.domains.contracts.evaluation import METRICS, MetricId
from uml_generator.domains.contracts.search import (
    QueryType,
    SearchMode,
    SearchTarget,
    allowed_modes,
    search_path,
)
from uml_generator.domains.reference_guard import reference_matches_excluded
from uml_generator.env import redact

logger = logging.getLogger(__name__)

MAX_K = 10
SPEC_CHARS = 1200
DIAGRAM_CHARS = 2500
NOTE_CHARS = 300
SEARCH_TIMEOUT_SECONDS = 30.0
DEFAULT_EVALUATION_TIMEOUT_SECONDS = 180.0

SESSION_HEADER = "X-CompoGen-Session"

_TRANSPORTS: dict[str, httpx.AsyncBaseTransport | None] = {"search": None, "evaluation": None}


def set_transports(
    search: httpx.AsyncBaseTransport | None = None,
    evaluation: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Route the service calls through custom transports (tests: ``httpx.ASGITransport(app)``)."""
    _TRANSPORTS["search"], _TRANSPORTS["evaluation"] = search, evaluation


class ToolError(Exception):
    """A handled tool failure, returned to the agent as ``{"ok": false, "error": message}``."""


def _client(service: str, hidden: AgentHiddenContext, timeout: float) -> httpx.AsyncClient:
    variable = "SEARCH_SERVICE_URL" if service == "search" else "EVALUATION_SERVICE_URL"
    transport = _TRANSPORTS[service]
    base_url = os.environ.get(variable, "").strip()
    if not base_url and transport is None:
        raise ToolError(f"The {service} service is not configured.")
    headers = {SESSION_HEADER: hidden.session_id} if hidden.session_id else {}
    return httpx.AsyncClient(base_url=base_url or "http://testserver", transport=transport,
                             timeout=timeout, headers=headers)


async def _request(service: str, hidden: AgentHiddenContext, method: str, path: str, *,
                   json: Any = None, timeout: float = SEARCH_TIMEOUT_SECONDS) -> Any:
    try:
        async with _client(service, hidden, timeout) as client:
            response = await client.request(method, path, json=json)
    except httpx.TimeoutException as exc:
        raise ToolError(f"The {service} service timed out.") from exc
    except httpx.HTTPError as exc:
        raise ToolError(f"The {service} service is unreachable ({type(exc).__name__}).") from exc
    if response.status_code >= 400:
        detail = ""
        try:
            body = response.json()
            detail = body.get("detail") if isinstance(body, dict) else ""
        except ValueError:
            pass
        if not isinstance(detail, str):
            detail = ""
        raise ToolError(redact(f"{service} service: HTTP {response.status_code}. {detail}".strip()))
    return response.json()


def truncate(text: str | None, limit: int) -> str | None:
    if text is None or len(text) <= limit:
        return text
    return text[:limit].rstrip() + f" …[truncated, {len(text) - limit} more chars]"


def _round(value: Any) -> Any:
    return round(value, 3) if isinstance(value, float) else value


def _clamp_k(k: int) -> int:
    return max(1, min(MAX_K, int(k)))


_FENCE_RE = re.compile(r"```(?:plantuml|puml|uml)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


def strip_fences(diagram: str) -> str:
    """The PlantUML inside a markdown fence (last block), or the text itself."""
    blocks = _FENCE_RE.findall(diagram)
    return (blocks[-1] if blocks else diagram).strip()


def canonical_item_id(item_id: str) -> str:
    """The API form of an item id: the evaluation service also resolves the store key ``<dataset>/<item>``
    (``evaluation_api.engine.find_item``), which must not bypass the exclusion of ``<dataset>_<item>``."""
    return item_id.strip().replace("/", "_", 1)


def _excluded(hidden: AgentHiddenContext) -> set[str]:
    return {canonical_item_id(i) for i in hidden.exclude_item_ids}


def _error(exc: Exception) -> dict[str, Any]:
    return {"ok": False, "error": redact(str(exc))}


# --- search ------------------------------------------------------------------------------------------


async def _search(
    hidden: AgentHiddenContext, target: SearchTarget, query_type: QueryType, query: str,
    mode: str | None, datasets: list[str] | None, k: int,
) -> tuple[str, list[dict[str, Any]]]:
    modes = allowed_modes(target, query_type)
    try:
        search_mode = SearchMode(mode) if mode else modes[0]
    except ValueError:
        search_mode = None
    if search_mode not in modes:
        raise ToolError(f"Mode {mode!r} is not available here; allowed: {[m.value for m in modes]}.")
    excluded = _excluded(hidden)
    k = _clamp_k(k)
    body = {
        "query": query, "mode": search_mode.value, "datasets": datasets,
        "exclude_item_ids": sorted(excluded | set(hidden.exclude_item_ids)), "page_size": min(50, k + len(excluded)),
        "with_snippets": False,
    }
    page = await _request("search", hidden, "POST", search_path(target, query_type), json=body)
    # Server-side enforcement: never return an excluded item, whatever the search service did.
    hits = [h for h in page.get("hits", [])
            if isinstance(h.get("item_id"), str) and canonical_item_id(h["item_id"]) not in excluded][:k]
    return page.get("mode", search_mode.value), hits


async def _item(hidden: AgentHiddenContext, item_id: str, cache: dict[str, Any]) -> dict[str, Any]:
    if item_id not in cache:
        cache[item_id] = await _request("search", hidden, "GET", f"/v1/items/{item_id}")
    return cache[item_id]


def _diagram_of(detail: dict[str, Any], diagram_id: str | None) -> tuple[str | None, str | None]:
    diagrams = detail.get("diagrams") or []
    for d in diagrams:
        if diagram_id is None or d.get("diagram_id") == diagram_id:
            return d.get("diagram_id"), d.get("content")
    return (diagrams[0].get("diagram_id"), diagrams[0].get("content")) if diagrams else (None, None)


async def search_specifications(
    hidden: AgentHiddenContext, query: str, mode: str = "lexical",
    datasets: list[str] | None = None, k: int = 3,
) -> dict[str, Any]:
    try:
        used_mode, hits = await _search(hidden, SearchTarget.SPECIFICATIONS, QueryType.TEXT,
                                        query, mode, datasets, k)
        cache: dict[str, Any] = {}
        out = []
        for hit in hits:
            detail = await _item(hidden, hit["item_id"], cache)
            diagram_id, diagram = _diagram_of(detail, None)
            out.append({
                "item_id": hit["item_id"], "dataset": hit.get("dataset"), "title": hit.get("title"),
                "score": _round(hit.get("score")),
                "specification": truncate(detail.get("specification"), SPEC_CHARS),
                "diagram_id": diagram_id, "diagram": truncate(diagram, DIAGRAM_CHARS),
            })
    except ToolError as exc:
        return _error(exc)
    return {"ok": True, "kind": "search_results", "target": "specifications", "mode": used_mode,
            "hits": out}


async def search_diagrams(
    hidden: AgentHiddenContext, query_text: str | None = None, query_diagram: str | None = None,
    mode: str | None = None, datasets: list[str] | None = None, k: int = 3,
) -> dict[str, Any]:
    if bool(query_text) == bool(query_diagram):
        return {"ok": False, "error": "Pass exactly one of query_text or query_diagram."}
    query_type = QueryType.TEXT if query_text else QueryType.DIAGRAM
    query = query_text if query_text else strip_fences(query_diagram or "")
    try:
        used_mode, hits = await _search(hidden, SearchTarget.DIAGRAMS, query_type, query, mode, datasets, k)
        cache: dict[str, Any] = {}
        out = []
        for hit in hits:
            detail = await _item(hidden, hit["item_id"], cache)
            diagram_id, diagram = _diagram_of(detail, hit.get("diagram_id"))
            out.append({
                "item_id": hit["item_id"], "diagram_id": diagram_id, "dataset": hit.get("dataset"),
                "title": hit.get("title"), "score": _round(hit.get("score")),
                "diagram": truncate(diagram, DIAGRAM_CHARS),
            })
    except ToolError as exc:
        return _error(exc)
    return {"ok": True, "kind": "search_results", "target": "diagrams", "query_type": query_type.value,
            "mode": used_mode, "hits": out}


# --- evaluation --------------------------------------------------------------------------------------


AGENT_HEURISTIC_FIELDS = ("name", "value", "direction")
"""Heuristic fields shown to the agent (no ``expert_median``)."""


def _compact_result(result: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"metric": result.get("metric"), "status": result.get("status")}
    if result.get("raw_value") is not None:
        out["value"] = _round(result["raw_value"])
    if result.get("threshold") is not None:
        out["threshold"] = _round(result["threshold"])
    if result.get("decision") is not None:
        out["passed"] = result["decision"]
    status = result.get("calibration_status")
    if status in ("provisional", "stale"):
        out["calibration"] = status
    # Leak audit (M4): `details` (reference ids / per-reference scores, expert medians by dataset) are never
    # forwarded, only a short reason. Expert medians are computed over all expert diagrams, the target's
    # included, so they stay in the human-facing evaluation service / UI and are not shown to the agent.
    note = result.get("error") or result.get("calibration_reason") or (result.get("details") or {}).get("reason")
    if note:
        out["note"] = truncate(str(note), NOTE_CHARS)
    if result.get("heuristics"):
        out["heuristics"] = [
            {k: _round(h.get(k)) for k in AGENT_HEURISTIC_FIELDS if h.get(k) is not None}
            for h in result["heuristics"]
        ]
    return out


NO_REFERENCE_REASON = "needs a reference diagram; none is available for this generation"


def user_reference(hidden: AgentHiddenContext) -> str | None:
    """The user's reference diagram, unless it is a (near-)copy of an excluded item's diagram (defense in
    depth: the generation service already rejects such requests). Fails closed: if the check cannot run,
    the reference is not used. The agent is not told why (no information about excluded items)."""
    if not hidden.reference_diagram:
        return None
    try:
        leaked = reference_matches_excluded(hidden.reference_diagram, hidden.exclude_item_ids)
    except Exception as exc:  # noqa: BLE001 - e.g. dataset store unavailable
        logger.warning("reference guard failed (%s); the user reference is not used", type(exc).__name__)
        return None
    if leaked:
        logger.warning("user reference matches an excluded item; not used")
        return None
    return hidden.reference_diagram


JUDGE_METRICS = frozenset({MetricId.LLM_JUDGE_SPEC, MetricId.LLM_JUDGE_REFERENCE})
UNAVAILABLE_REASON = "not available for this specification"


def _judge_blocked(hidden: AgentHiddenContext) -> bool:
    """True when the judge must not run: its prompt hardcodes the specification and expert diagram of some
    dataset items, so it is off if the target (or any excluded item) is one of them. Fails closed."""
    excluded = _excluded(hidden)
    if not excluded:
        return False
    try:
        from uml_generator.evaluation_api.judge_few_shots import judge_few_shot_item_ids
        return bool(excluded & judge_few_shot_item_ids())
    except Exception as exc:  # noqa: BLE001 - e.g. dataset store unavailable
        logger.warning("judge few-shot check failed (%s); judge metrics are not used", type(exc).__name__)
        return True


async def evaluate_diagram(
    hidden: AgentHiddenContext, diagram: str, metrics: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluates a candidate. Extrinsic metrics compare only against the user's reference diagram (hidden
    context); without one they are reported in ``ignored_metrics``. No dataset diagram is ever a reference."""
    allowed = set(hidden.allowed_metrics) if hidden.allowed_metrics is not None else None
    reference = user_reference(hidden)
    has_reference = reference is not None
    ignored: list[dict[str, str]] = []
    requested: list[MetricId] = []
    if metrics is None:
        # G20: the default excludes the metrics that need the user's reference
        # diagram — the same effective default the workbench form renders
        # (they are opt-in). The agent can still request them explicitly;
        # list_metrics reports the flag either way.
        if allowed is not None:
            requested = [
                m for m in METRICS if m in allowed and not METRICS[m].needs_reference
            ]
        else:
            requested = [
                m.id for m in METRICS.values()
                if m.in_default_suite and not m.needs_reference
            ]
    else:
        for name in dict.fromkeys(metrics):
            try:
                metric = MetricId(name)
            except ValueError:
                ignored.append({"metric": name, "reason": "unknown metric"})
                continue
            if allowed is not None and metric not in allowed:
                ignored.append({"metric": name, "reason": "not allowed for this generation"})
            else:
                requested.append(metric)
    judge_blocked = _judge_blocked(hidden)
    selected: list[str] = []
    for metric in requested:
        if judge_blocked and metric in JUDGE_METRICS:
            ignored.append({"metric": metric.value, "reason": UNAVAILABLE_REASON})
        elif METRICS[metric].needs_reference and not has_reference:
            ignored.append({"metric": metric.value, "reason": NO_REFERENCE_REASON})
        else:
            selected.append(metric.value)
    if not selected:
        return {"ok": False, "error": "None of the requested metrics is available.", "ignored_metrics": ignored}

    body: dict[str, Any] = {"candidate": strip_fences(diagram), "metrics": selected}
    if hidden.specification:
        body["specification"] = hidden.specification
    if has_reference and any(METRICS[MetricId(m)].needs_reference for m in selected):
        body["reference"] = {"text": strip_fences(reference or "")}
    timeout = float(os.environ.get("MCP_EVALUATION_TIMEOUT_SECONDS") or DEFAULT_EVALUATION_TIMEOUT_SECONDS)
    try:
        report = await _request("evaluation", hidden, "POST", "/v1/evaluate", json=body, timeout=timeout)
    except ToolError as exc:
        return _error(exc)
    out: dict[str, Any] = {
        "ok": True, "kind": "evaluation",
        "results": [_compact_result(r) for r in report.get("results", [])],
    }
    if "reference" in body:
        out["reference"] = "user"  # compared against the user's reference diagram
    if ignored:
        out["ignored_metrics"] = ignored
    return out


async def list_metrics(hidden: AgentHiddenContext) -> dict[str, Any]:
    try:
        catalog = await _request("evaluation", hidden, "GET", "/v1/metrics")
        infos = catalog.get("metrics", [])
    except ToolError as exc:  # the static registry still describes the metrics
        logger.info("list_metrics: evaluation service unavailable (%s); using the static registry", exc)
        infos = [m.model_dump(mode="json") for m in METRICS.values()]
    allowed = {m.value for m in hidden.allowed_metrics} if hidden.allowed_metrics is not None else None
    out = [
        {"id": m["id"], "name": m.get("name"), "mode": m.get("mode"),
         "needs_reference": m.get("needs_reference"), "default": m.get("in_default_suite"),
         "description": truncate(m.get("description"), NOTE_CHARS)}
        for m in infos if allowed is None or m["id"] in allowed
    ]
    return {"ok": True, "kind": "metrics", "metrics": out,
            "note": "Metrics with needs_reference=true run only when the user provided a reference diagram "
                    f"({'available' if user_reference(hidden) else 'not available'} for this generation)."}
