"""MCP service (PLAN M4): search + evaluation as MCP tools for agents.

An MCP SDK ``FastMCP`` server (streamable HTTP, stateless, JSON responses) mounted inside the service's
FastAPI app: the MCP endpoint is ``POST /mcp`` and ``GET /health`` stays. Tools (``tools.py``):
``search_specifications``, ``search_diagrams``, ``evaluate_diagram``, ``list_metrics``. The hidden
generation context (excluded items, target specification, session id, allowed metrics) arrives in the
request ``_meta`` (``domains/contracts/agent.py``) and is never part of the tool schemas.

The service is only reachable on the internal compose network, so DNS-rebinding protection is off unless
``MCP_ALLOWED_HOSTS`` (comma-separated ``host:port`` values) is set.

Run: ``uvicorn uml_generator.services.mcp.app:app``.
"""
from __future__ import annotations

import contextlib
import os
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import FastAPI
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field

from uml_generator.domains.contracts.agent import (
    AGENT_TOOLS,
    HIDDEN_CONTEXT_META_KEY,
    AgentHiddenContext,
)
from uml_generator.services.common import create_service_app
from uml_generator.services.mcp import tools

MCP_PATH = "/mcp"

_DESCRIPTIONS = {t.id: t.description for t in AGENT_TOOLS}

INSTRUCTIONS = (
    "Tools for designing UML component diagrams in PlantUML: search the reference datasets for similar "
    "systems and diagrams, and evaluate a candidate diagram (syntax, fit to the target specification, "
    "structural heuristics)."
)

Datasets = Annotated[list[str] | None, Field(description="Dataset ids to search; omit for all datasets.")]
K = Annotated[int, Field(ge=1, le=tools.MAX_K, description="Number of results (1-10).")]


def hidden_context(ctx: Context | None) -> AgentHiddenContext:
    """The hidden generation context from the request ``_meta`` (empty when absent)."""
    try:
        meta = ctx.request_context.meta if ctx is not None else None
    except (ValueError, AttributeError):  # outside a request
        meta = None
    raw = None
    if meta is not None:
        raw = (meta.model_extra or {}).get(HIDDEN_CONTEXT_META_KEY)
    if not isinstance(raw, dict):
        return AgentHiddenContext()
    return AgentHiddenContext.model_validate(raw)


def create_mcp_server() -> FastMCP:
    """A fresh ``FastMCP`` server with the four tools (one per app: its session manager runs once)."""
    allowed_hosts = [h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(allowed_hosts),
        allowed_hosts=allowed_hosts,
    )
    server = FastMCP(
        "compogen",
        instructions=INSTRUCTIONS,
        stateless_http=True,
        json_response=True,
        streamable_http_path=MCP_PATH,
        transport_security=security,
    )

    @server.tool(description=_DESCRIPTIONS["search_specifications"])
    async def search_specifications(
        query: Annotated[str, Field(min_length=1, description="Text describing the system or its features.")],
        mode: Annotated[Literal["lexical", "semantic"], Field(description="lexical (BM25) or semantic.")] = "lexical",
        datasets: Datasets = None,
        k: K = 3,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        return await tools.search_specifications(hidden_context(ctx), query, mode, datasets, k)

    @server.tool(description=_DESCRIPTIONS["search_diagrams"]
                 + " Pass exactly one of query_text or query_diagram.")
    async def search_diagrams(
        query_text: Annotated[str | None, Field(description="Text query (semantic, cross-modal).")] = None,
        query_diagram: Annotated[str | None, Field(description="PlantUML diagram query.")] = None,
        mode: Annotated[
            Literal["semantic", "structural"] | None,
            Field(description="semantic (default) or structural (diagram queries only)."),
        ] = None,
        datasets: Datasets = None,
        k: K = 3,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        return await tools.search_diagrams(hidden_context(ctx), query_text, query_diagram, mode, datasets, k)

    @server.tool(description=_DESCRIPTIONS["evaluate_diagram"]
                 + " Omit metrics for the default suite; call list_metrics for the ids.")
    async def evaluate_diagram(
        diagram: Annotated[str, Field(min_length=1, description="The candidate PlantUML diagram.")],
        metrics: Annotated[list[str] | None, Field(description="Metric ids; omit for the default suite.")] = None,
        reference_item_id: Annotated[
            str | None,
            Field(description="Optional dataset item (from a search result) to compare against."),
        ] = None,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        return await tools.evaluate_diagram(hidden_context(ctx), diagram, metrics, reference_item_id)

    @server.tool(description=_DESCRIPTIONS["list_metrics"])
    async def list_metrics(ctx: Context | None = None) -> dict[str, Any]:
        return await tools.list_metrics(hidden_context(ctx))

    return server


def create_app() -> FastAPI:
    """The FastAPI service app with ``/health`` and the MCP endpoint at ``/mcp``."""
    server = create_mcp_server()
    mcp_app = server.streamable_http_app()  # creates the session manager

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with server.session_manager.run():
            yield

    service = create_service_app(
        "mcp",
        title="CompoGen MCP service",
        description="MCP tools for agents (search + evaluation) over streamable HTTP at `/mcp`.",
    )
    service.router.lifespan_context = lifespan
    service.state.mcp_server = server
    service.mount("/", mcp_app)  # after /health, so the FastAPI routes match first
    return service


app = create_app()
