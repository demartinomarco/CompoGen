"""In-process agentic diagram tools (offline CLI runs; the services use the MCP tools, PLAN M4).

``DiagramToolProvider`` is imported lazily so that importing the context does not load the tools.
"""
from typing import Any

from uml_generator.inference.diagram_tools.context import DiagramToolContext

__all__ = ["DiagramToolContext", "DiagramToolProvider"]


def __getattr__(name: str) -> Any:
    if name == "DiagramToolProvider":
        from uml_generator.inference.diagram_tools.registry import DiagramToolProvider

        return DiagramToolProvider
    raise AttributeError(name)
