"""MCP client adapter for agentic generation (PLAN M4).

``McpToolProvider`` implements the ``DiagramToolProvider`` interface (``tool_specs()`` / ``execute()``)
on top of the MCP server (``services/mcp``), so the provider tool-call loops (``inference/clients/*``,
``agentic_tools.py``) are unchanged.

Hidden context: the executor's ``DiagramToolContext`` carries the excluded items, the target specification,
the session id, the allowed metrics and the user's reference diagram (if any). They are sent as the MCP request ``_meta``
(``HIDDEN_CONTEXT_META_KEY``) and never appear in the tool schemas the LLM sees; arguments the LLM adds
beyond a tool's schema are dropped before forwarding.

Backend selection (``tool_provider_from_env``): ``AGENTIC_TOOL_BACKEND=mcp|inprocess``. The generation
service defaults to ``mcp`` (``MCP_SERVICE_URL``) and refuses ``inprocess`` (fail fast at startup:
the in-process tools compare against the target's own diagram, not leak-safe); offline CLI runs default to
the in-process ``DiagramToolProvider`` and log a warning.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterable
from typing import Any

from uml_generator.domains.contracts.agent import HIDDEN_CONTEXT_META_KEY, AgentHiddenContext
from uml_generator.domains.inference import ToolResult, ToolSpec
from uml_generator.env import redact
from uml_generator.inference.diagram_tools.context import DiagramToolContext

logger = logging.getLogger(__name__)

AGENTIC_TOOL_BACKEND_VARIABLE = "AGENTIC_TOOL_BACKEND"
MCP_SERVICE_URL_VARIABLE = "MCP_SERVICE_URL"
TOOL_SPECS_TTL_SECONDS = 300.0

SessionFactory = Callable[[], contextlib.AbstractAsyncContextManager[Any]]
"""Returns an async context manager yielding an initialised ``mcp.ClientSession``."""


def simplify_schema(schema: Any) -> Any:
    """Provider-friendly JSON schema: drops ``title`` and turns ``anyOf [X, null]`` into ``X`` (the
    optional parameters are not required anyway; some providers reject ``anyOf``)."""
    if isinstance(schema, list):
        return [simplify_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: simplify_schema(v) for k, v in schema.items() if k != "title" or not isinstance(v, str)}
    if "properties" in schema:
        out["properties"] = {name: simplify_schema(p) for name, p in schema["properties"].items()}
    variants = out.get("anyOf")
    if isinstance(variants, list):
        non_null = [v for v in variants if v != {"type": "null"}]
        if len(non_null) == 1 and len(non_null) < len(variants):
            out.pop("anyOf")
            out = {**non_null[0], **out}
            if out.get("default", ...) is None:
                out.pop("default")
    return out


def hidden_context_of(context: DiagramToolContext) -> AgentHiddenContext:
    return AgentHiddenContext(
        exclude_item_ids=list(context.exclude_item_ids),
        specification=context.specification,
        session_id=context.session_id,
        allowed_metrics=list(context.allowed_metrics) if context.allowed_metrics is not None else None,
        # Only the user's reference, never the target's own diagram (context.reference_diagram).
        reference_diagram=context.user_reference_diagram,
    )


def _run(coro_factory: Callable[[], Any]) -> Any:
    """Runs a coroutine from sync code (in a helper thread when an event loop is already running)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(coro_factory())).result()


class McpToolProvider:
    """``tool_specs()`` / ``execute()`` over an MCP server (streamable HTTP by default)."""

    def __init__(
        self,
        url: str | None = None,
        *,
        session_factory: SessionFactory | None = None,
        timeout_seconds: float = 240.0,
    ) -> None:
        self.url = url
        self.timeout_seconds = timeout_seconds
        self._session_factory = session_factory or self._http_session
        self._specs: list[ToolSpec] | None = None
        self._specs_at = 0.0
        self._lock = threading.Lock()

    @contextlib.asynccontextmanager
    async def _http_session(self) -> AsyncIterator[Any]:
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client

        if not self.url:
            raise RuntimeError(f"{MCP_SERVICE_URL_VARIABLE} is not set (agentic tools over MCP).")
        http_client = create_mcp_http_client(timeout=httpx.Timeout(30, read=self.timeout_seconds))
        async with http_client, streamable_http_client(self.url, http_client=http_client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session

    # --- specs -------------------------------------------------------------------------------------

    def _all_specs(self) -> list[ToolSpec]:
        with self._lock:
            if self._specs is None or time.monotonic() - self._specs_at > TOOL_SPECS_TTL_SECONDS:
                async def fetch() -> list[ToolSpec]:
                    async with self._session_factory() as session:
                        listed = await session.list_tools()
                    return [
                        ToolSpec(name=t.name, description=t.description or "",
                                 input_schema=simplify_schema(t.inputSchema))
                        for t in listed.tools
                    ]
                try:
                    self._specs = _run(fetch)
                except Exception as exc:  # noqa: BLE001 - re-raised without the URL
                    raise RuntimeError(redact(f"MCP server unavailable: {type(exc).__name__}: {exc}")) from None
                self._specs_at = time.monotonic()
            return list(self._specs)

    def tool_specs(self, enabled_tools: Iterable[str] | None = None) -> list[ToolSpec]:
        specs = self._all_specs()
        if enabled_tools is None:
            return specs
        by_name = {s.name: s for s in specs}
        requested = tuple(enabled_tools)
        unknown = sorted(set(requested) - set(by_name))
        if unknown:
            raise ValueError(f"Unknown enabled agent tools: {', '.join(unknown)}")
        return [by_name[name] for name in requested]

    def specs(self) -> list[ToolSpec]:
        return self.tool_specs()

    def tool_use_instructions(self, tool_names: list[str]) -> str:
        """The instructions the executor appends to the last user message (only the available tools)."""
        parts = ["\n\nAvailable tools: " + ", ".join(tool_names) + "."]
        if any(name.startswith("search_") for name in tool_names):
            parts.append("Use the search tools to look up similar reference systems and diagrams if helpful.")
        if "evaluate_diagram" in tool_names:
            parts.append("Call evaluate_diagram on your candidate diagram (start with metrics=[\"syntax\"]) to "
                         "check it against the specification.")
        parts.append("Revise the diagram based on the tool feedback. When you are done, return only the final "
                     "PlantUML diagram and no explanation.")
        return " ".join(parts)

    # --- execute -----------------------------------------------------------------------------------

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        context: DiagramToolContext,
        call_id: str | None = None,
    ) -> ToolResult:
        call_id = call_id or tool_name
        try:
            spec = {s.name: s for s in self._all_specs()}.get(tool_name)
            if spec is None:
                return ToolResult(call_id=call_id, name=tool_name,
                                  content={"ok": False, "error": f"Unknown tool: {tool_name}"})
            allowed = set((spec.input_schema or {}).get("properties", {}))
            # Only the schema's arguments are forwarded: the LLM cannot pass hidden parameters.
            forwarded = {k: v for k, v in (arguments or {}).items() if k in allowed}
            meta = {HIDDEN_CONTEXT_META_KEY: hidden_context_of(context).model_dump(mode="json")}

            async def call() -> Any:
                async with self._session_factory() as session:
                    return await session.call_tool(tool_name, forwarded, meta=meta)

            result = _run(call)
            content = self._content(result)
        except Exception as exc:  # noqa: BLE001 - reported to the model as a failed tool call
            content = {"ok": False, "error": redact(f"{type(exc).__name__}: {exc}")}
        return ToolResult(call_id=call_id, name=tool_name, content=content)

    @staticmethod
    def _content(result: Any) -> dict[str, Any]:
        text = "\n".join(getattr(c, "text", "") for c in (result.content or []) if getattr(c, "text", None))
        if result.isError:
            return {"ok": False, "error": redact(text or "Tool failed.")}
        structured = result.structuredContent
        if isinstance(structured, dict):
            # FastMCP wraps non-object return values in {"result": ...}
            return structured
        try:
            parsed = json.loads(text)
        except ValueError:
            return {"ok": True, "text": text}
        return parsed if isinstance(parsed, dict) else {"ok": True, "result": parsed}


INPROCESS_WARNING = (
    "AGENTIC_TOOL_BACKEND=inprocess: the in-process agent tools compare candidates against the target's own "
    "expert diagram (by design, for offline CLI experiments). This is NOT leak-safe; the services refuse it."
)
SERVICE_INPROCESS_ERROR = (
    "AGENTIC_TOOL_BACKEND=inprocess is not allowed in the services: the in-process agent tools compare "
    "against the target's own diagram (not leak-safe). Use AGENTIC_TOOL_BACKEND=mcp (default) with "
    "MCP_SERVICE_URL; the in-process backend is for offline CLI runs only."
)
_warned_inprocess = False


def selected_backend(default: str) -> str:
    return (os.environ.get(AGENTIC_TOOL_BACKEND_VARIABLE) or default).strip().lower()


def require_service_tool_backend() -> None:
    """Fail fast in the services (startup) when the in-process backend is configured."""
    if selected_backend("mcp") == "inprocess":
        raise RuntimeError(SERVICE_INPROCESS_ERROR)


def tool_provider_from_env(
    default: str = "inprocess", embedder_factory: Any = None, *, allow_inprocess: bool = True,
) -> Any:
    """The agentic tool provider selected by ``AGENTIC_TOOL_BACKEND`` (``mcp`` or ``inprocess``).

    ``allow_inprocess=False`` (services) refuses the in-process backend; offline runs get a warning."""
    global _warned_inprocess
    backend = selected_backend(default)
    if backend == "mcp":
        return McpToolProvider(os.environ.get(MCP_SERVICE_URL_VARIABLE) or None)
    if backend == "inprocess":
        if not allow_inprocess:
            raise RuntimeError(SERVICE_INPROCESS_ERROR)
        if not _warned_inprocess:
            logger.warning(INPROCESS_WARNING)
            _warned_inprocess = True
        from uml_generator.inference.diagram_tools.registry import DiagramToolProvider

        return DiagramToolProvider(embedder_factory=embedder_factory)
    raise ValueError(f"{AGENTIC_TOOL_BACKEND_VARIABLE} must be 'mcp' or 'inprocess', not {backend!r}.")
