from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from uml_generator.domains.inference import ToolResult, ToolSpec
from uml_generator.inference.diagram_tools.all_checks_tool import AllChecksTool
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.codebleu_tool import CodeBLEUCheckTool
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.embedding_tool import EmbeddingSimilarityCheckTool
from uml_generator.inference.diagram_tools.graph_similarity_tool import GraphSimilarityCheckTool
from uml_generator.inference.diagram_tools.llm_self_eval_tool import LLMSelfEvalCheckTool
from uml_generator.inference.diagram_tools.syntax_tool import SyntaxCheckTool


class DiagramToolProvider:
    ALL_CHECKS = "all_checks"
    SYNTAX_CHECK = "syntax_check"
    CODEBLEU_CHECK = "codebleu_check"
    EMBEDDING_SIMILARITY_CHECK = "embedding_similarity_check"
    GRAPH_SIMILARITY_CHECK = "graph_similarity_check"
    LLM_SELF_EVAL_CHECK = "llm_self_eval_check"

    DEFAULT_ATOMIC_TOOLS = (
        SYNTAX_CHECK,
        CODEBLEU_CHECK,
        EMBEDDING_SIMILARITY_CHECK,
        GRAPH_SIMILARITY_CHECK,
        LLM_SELF_EVAL_CHECK,
    )
    DEFAULT_TOOLS = (ALL_CHECKS, *DEFAULT_ATOMIC_TOOLS)

    def __init__(self, tools: Iterable[DiagramTool] | None = None) -> None:
        if tools is None:
            atomic_tools = (
                SyntaxCheckTool(),
                CodeBLEUCheckTool(),
                EmbeddingSimilarityCheckTool(),
                GraphSimilarityCheckTool(),
                LLMSelfEvalCheckTool(),
            )
            registered_tools = (*atomic_tools, AllChecksTool(atomic_tools))
        else:
            registered_tools = tuple(tools)

        self._tools_by_name = {tool.name: tool for tool in registered_tools}

    def tool_specs(
        self,
        enabled_tools: Iterable[str] | None = None,
    ) -> list[ToolSpec]:
        return [self._tools_by_name[name].spec() for name in self._tool_names(enabled_tools)]

    def specs(self) -> list[ToolSpec]:
        return self.tool_specs()

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        context: DiagramToolContext,
        call_id: str | None = None,
    ) -> ToolResult:
        tool = self._tools_by_name.get(tool_name)
        if tool is None:
            content = {
                "ok": False,
                "error": f"Unknown diagram tool: {tool_name}",
            }
        else:
            try:
                content = tool.execute(arguments, context)
            except Exception as exc:
                content = {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }

        return ToolResult(
            call_id=call_id or tool_name,
            name=tool_name,
            content=content,
        )

    def _tool_names(self, enabled_tools: Iterable[str] | None) -> tuple[str, ...]:
        requested = tuple(enabled_tools) if enabled_tools is not None else self.DEFAULT_TOOLS

        unknown = sorted(set(requested) - set(self._tools_by_name))
        if unknown:
            raise ValueError(f"Unknown enabled diagram tools: {', '.join(unknown)}")

        return requested
