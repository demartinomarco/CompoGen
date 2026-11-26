"""MCP service placeholder (PLAN M4).

Only ``GET /health`` for now. M4 replaces this with an MCP SDK ``FastMCP`` server (streamable HTTP)
exposing ``search_specifications``, ``search_diagrams``, ``evaluate_diagram`` and ``list_metrics``; the
health route can be kept by mounting the MCP app inside this FastAPI app.

Run: ``uvicorn uml_generator.services.mcp.app:app``.
"""
from __future__ import annotations

from uml_generator.services.common import create_service_app

app = create_service_app(
    "mcp",
    title="CompoGen MCP service",
    description="MCP tools for agents (search + evaluation). Placeholder until M4.",
)
