from __future__ import annotations

from typing import Any, Protocol

from uml_generator.domains.inference import ToolSpec
from uml_generator.inference.diagram_tools.context import DiagramToolContext


class DiagramTool(Protocol):
    name: str

    def spec(self) -> ToolSpec:
        ...

    def execute(
        self,
        arguments: dict[str, Any],
        context: DiagramToolContext,
    ) -> dict[str, Any]:
        ...
