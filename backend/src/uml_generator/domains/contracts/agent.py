"""Agent tool contracts (PLAN M4): the MCP tool catalogue and the hidden context of a generation.

The MCP server (``services/mcp``) and the generation-side MCP client adapter
(``inference/mcp_tool_provider.py``) share these definitions; ``GET /v1/capabilities`` lists
``AGENT_TOOLS`` and ``AGENT_METRICS`` (frontend gap G4).

Hidden context: the generation service (never the LLM) sends ``AgentHiddenContext`` in the MCP request
``_meta`` under ``HIDDEN_CONTEXT_META_KEY``. None of its fields appear in the tool schemas the LLM sees,
and the MCP server enforces it (excluded items never appear in search results and cannot be used as an
evaluation reference; the target specification is used by ``evaluate_diagram`` without the LLM passing it).
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from uml_generator.domains.contracts.common import ContractModel
from uml_generator.domains.contracts.evaluation import METRICS, MetricId

HIDDEN_CONTEXT_META_KEY = "compogen/hidden_context"
"""Key of the hidden context in the MCP request ``_meta``."""

SEARCH_SPECIFICATIONS = "search_specifications"
SEARCH_DIAGRAMS = "search_diagrams"
EVALUATE_DIAGRAM = "evaluate_diagram"
LIST_METRICS = "list_metrics"


class AgentToolInfo(ContractModel):
    """An agent (MCP) tool as listed in ``GET /v1/capabilities``."""

    id: str
    label: str
    description: str


AGENT_TOOLS: tuple[AgentToolInfo, ...] = (
    AgentToolInfo(
        id=SEARCH_SPECIFICATIONS, label="Search specifications",
        description="Find dataset systems whose specification matches a text query (lexical or semantic); "
        "returns their specification excerpt and expert diagram.",
    ),
    AgentToolInfo(
        id=SEARCH_DIAGRAMS, label="Search diagrams",
        description="Find expert diagrams similar to a text query or to a PlantUML diagram "
        "(semantic or structural).",
    ),
    AgentToolInfo(
        id=EVALUATE_DIAGRAM, label="Evaluate diagram",
        description="Check a candidate PlantUML diagram: syntax, semantic fit to the target specification, "
        "structural heuristics (default suite or selected metrics).",
    ),
    AgentToolInfo(
        id=LIST_METRICS, label="List metrics",
        description="List the metrics evaluate_diagram can compute.",
    ),
)
AGENT_TOOL_IDS: tuple[str, ...] = tuple(t.id for t in AGENT_TOOLS)

AGENT_METRICS: tuple[MetricId, ...] = tuple(m.id for m in METRICS.values() if not m.needs_reference)
"""Metrics a user can allow for the agent (``agentic.metrics``): the intrinsic ones. The target's reference
diagram is hidden from the agent (leak prevention), so extrinsic metrics only run against another,
non-excluded item passed as ``reference_item_id``."""


class AgentHiddenContext(BaseModel):
    """Hidden per-generation context injected by the generation service (MCP ``_meta``)."""

    model_config = ConfigDict(extra="ignore")

    exclude_item_ids: list[str] = Field(default_factory=list)
    specification: str | None = Field(default=None, description="Target specification (evaluate_diagram).")
    session_id: str | None = None
    allowed_metrics: list[MetricId] | None = Field(
        default=None, description="Metrics evaluate_diagram may run (agentic.metrics); None = any."
    )
