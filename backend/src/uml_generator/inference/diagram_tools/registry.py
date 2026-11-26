from __future__ import annotations

"""Registry for diagram tools used during inference.

This module provides the DiagramToolProvider, which manages the instantiation,
specification, and execution of various tools used to evaluate and check
the quality of generated UML diagrams.
"""

from collections.abc import Iterable
from typing import Any

from uml_generator.domains.inference import ToolResult, ToolSpec
from uml_generator.inference.diagram_tools.all_checks_tool import AllChecksTool
from uml_generator.inference.diagram_tools.base import DiagramTool
from uml_generator.inference.diagram_tools.codebleu_tool import CodeBLEUCheckTool
from uml_generator.evalutation.embedding_cache import EmbedderFactory
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.diagram_tools.embedding_tool import EmbeddingSimilarityCheckTool
from uml_generator.inference.diagram_tools.graph_similarity_tool import GraphSimilarityCheckTool
from uml_generator.inference.diagram_tools.llm_self_eval_tool import LLMSelfEvalCheckTool
from uml_generator.inference.diagram_tools.syntax_tool import SyntaxCheckTool


class DiagramToolProvider:
    """Provider that manages a registry of diagram tools.

    This class is responsible for maintaining a mapping of tool names to tool
    implementations, providing their specifications for LLM tool-calling,
    and executing them with a given context.

    Attributes:
        ALL_CHECKS (str): Identifier for the composite check tool.
        SYNTAX_CHECK (str): Identifier for the syntax check tool.
        CODEBLEU_CHECK (str): Identifier for the CodeBLEU check tool.
        EMBEDDING_SIMILARITY_CHECK (str): Identifier for the embedding similarity tool.
        GRAPH_SIMILARITY_CHECK (str): Identifier for the graph similarity tool.
        LLM_SELF_EVAL_CHECK (str): Identifier for the LLM self-evaluation tool.
        DEFAULT_ATOMIC_TOOLS (tuple[str, ...]): The set of basic check tools.
        DEFAULT_TOOLS (tuple[str, ...]): All default tools, including the composite one.
    """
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

    def __init__(
        self,
        tools: Iterable[DiagramTool] | None = None,
        *,
        embedder_factory: EmbedderFactory | None = None,
    ) -> None:
        """Initializes the tool provider.

        Args:
            tools (Iterable[DiagramTool] | None): An optional iterable of tools to register.
                If None, a default set of tools is instantiated.
            embedder_factory: Returns the embedder of a model name for the embedding and
                graph-similarity tools. Defaults to the in-process `CodeEmbedding`.
        """
        if tools is None:
            atomic_tools = (
                SyntaxCheckTool(),
                CodeBLEUCheckTool(),
                EmbeddingSimilarityCheckTool(embedder_factory=embedder_factory),
                GraphSimilarityCheckTool(embedder_factory=embedder_factory),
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
        """Returns the specifications for the enabled diagram tools.

        Args:
            enabled_tools (Iterable[str] | None): A list of tool names to include.
                If None, uses the default set of tools.

        Returns:
            list[ToolSpec]: A list of tool specifications.

        Raises:
            ValueError: If any of the enabled_tools are not registered.
        """
        return [self._tools_by_name[name].spec() for name in self._tool_names(enabled_tools)]

    def specs(self) -> list[ToolSpec]:
        """Returns the specifications for all default tools.

        Returns:
            list[ToolSpec]: A list of tool specifications.
        """
        return self.tool_specs()

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        context: DiagramToolContext,
        call_id: str | None = None,
    ) -> ToolResult:
        """Executes a registered diagram tool.

        Args:
            tool_name (str): The name of the tool to execute.
            arguments (dict[str, Any]): The arguments passed to the tool.
            context (DiagramToolContext): The context in which the tool is executed.
            call_id (str | None): An optional unique identifier for the call.
                Defaults to the tool_name if not provided.

        Returns:
            ToolResult: The result of the tool execution, including status and content.
        """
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
        """Validates and resolves the list of tool names to be used.

        Args:
            enabled_tools (Iterable[str] | None): The requested tool names.
                If None, defaults to DEFAULT_TOOLS.

        Returns:
            tuple[str, ...]: The validated tuple of tool names.

        Raises:
            ValueError: If any requested tool name is not found in the registry.
        """
        requested = tuple(enabled_tools) if enabled_tools is not None else self.DEFAULT_TOOLS

        unknown = sorted(set(requested) - set(self._tools_by_name))
        if unknown:
            raise ValueError(f"Unknown enabled diagram tools: {', '.join(unknown)}")

        return requested
