"""Generation contracts: the unified request (PLAN §3.3) and the persisted record.

``GenerationRequest`` is what clients send (through the gateway) to the generation service. Fields
left as ``None`` are resolved server-side by ``domains.constraints.resolve_and_validate``, which also
applies the configuration constraints of PLAN §3.5. The **resolved** request is what gets persisted in
``GenerationRecord.config``.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal, Union

from pydantic import Field

from uml_generator.domains.contracts.common import ContractModel, ModelLocation
from uml_generator.domains.contracts.evaluation import MAX_DIAGRAM_CHARS, MetricId
from uml_generator.domains.contracts.issues import Adjustment
from uml_generator.domains.models import ModelHost, PromptFormat

FEW_SHOT_K_MIN = 0
FEW_SHOT_K_MAX = 3
RAG_K_MIN = 1
RAG_K_MAX = 5
AGENTIC_MAX_ITERATIONS_MAX = 16
# G12: default output cap of llama.cpp generations when the request leaves `decoding.max_tokens` unset
# (llama-server's own default is unlimited, so a looping model runs until the context is full). A
# diagram needs a few hundred tokens; thinking (CoT, or the agent's reasoning) needs room for the trace.
# Both are capped by the model's context size.
DEFAULT_MAX_TOKENS = 4096
DEFAULT_MAX_TOKENS_THINKING = 16384


class FewShotSelection(str, Enum):
    """How few-shot examples are chosen.

    ``random`` is the ICSA ``StaticFewShotSelector``; the similarity-based ones are only used together
    with RAG (selection = RAG mode, PLAN §3.4/§3.5).
    """

    RANDOM = "random"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"


class RagMode(str, Enum):
    """Retrieval mode for RAG examples."""

    LEXICAL = "lexical"
    SEMANTIC = "semantic"


class RagTarget(str, Enum):
    """What the RAG query is matched against."""

    SPEC = "spec"
    DIAGRAM = "diagram"


class ModelRef(ContractModel):
    """Reference to a catalog model (``resources/models.json``)."""

    host: ModelHost
    model: str = Field(min_length=1, description="Catalog `model` id, also sent as `model` to the endpoint.")
    location: ModelLocation | None = Field(
        default=None, description="Filled from the catalog when omitted."
    )


class FewShotConfig(ContractModel):
    enabled: bool = False
    k: int = Field(default=0, ge=FEW_SHOT_K_MIN, le=FEW_SHOT_K_MAX)
    selection: FewShotSelection | None = Field(
        default=None,
        description="Resolved server-side: `random` without RAG, the RAG mode with RAG.",
    )
    datasets: list[str] | None = Field(
        default=None,
        description="Datasets to draw examples from. None = same dataset as the source item (ICSA) "
        "or all datasets for free-text specifications.",
    )


class RagConfig(ContractModel):
    enabled: bool = False
    k: int = Field(default=3, ge=RAG_K_MIN, le=RAG_K_MAX)
    mode: RagMode = RagMode.LEXICAL
    datasets: list[str] | None = Field(default=None, description="None = all datasets.")
    target: RagTarget = RagTarget.SPEC


class CotConfig(ContractModel):
    enabled: bool = Field(default=False, description="Native model thinking (no prompt-level fallback).")


class PromptingConfig(ContractModel):
    few_shot: FewShotConfig = Field(default_factory=FewShotConfig)
    rag: RagConfig = Field(default_factory=RagConfig)
    cot: CotConfig = Field(default_factory=CotConfig)
    grammar_prompting: bool = False
    gcd: bool = Field(default=False, description="Grammar-constrained decoding (llama.cpp only).")
    format: PromptFormat | None = Field(
        default=None,
        description="Prompt format. Resolved from the model capabilities when omitted (chat preferred).",
    )
    system_prompt: bool | None = Field(
        default=None,
        description="Use a system message. Resolved from `supports_system_prompt` when omitted.",
    )


class AgenticSettings(ContractModel):
    enabled: bool = False
    max_iterations: int = Field(default=4, ge=1, le=AGENTIC_MAX_ITERATIONS_MAX)
    tools: list[str] | None = Field(default=None, description="Tool names; None = all available tools.")
    thinking: bool | None = Field(
        default=None,
        description="Native thinking between the agent's tool calls (the loop alternates reasoning and tool "
        "use). Not the CoT prompting technique: CoT, few-shot and RAG are turned off in agentic mode. "
        "None = automatic, resolved to the model's supports_thinking.",
    )
    metrics: list[MetricId] | None = Field(
        default=None, description="Metrics the evaluation tool may use; None = default suite."
    )
    reference_diagram: str | None = Field(
        default=None, min_length=1, max_length=MAX_DIAGRAM_CHARS,
        description="Optional PlantUML reference diagram provided by the user. The agent's evaluate_diagram "
        "compares against it (extrinsic metrics); it reaches the tools only through the hidden context. The "
        "agent never compares against dataset diagrams.",
    )


class DecodingConfig(ContractModel):
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_k: int | None = Field(default=None, ge=1)
    max_tokens: int | None = Field(
        default=None, ge=1,
        description="Output token cap. Unset: DEFAULT_MAX_TOKENS (DEFAULT_MAX_TOKENS_THINKING with CoT or "
        "agent thinking) for llama.cpp models, within the context size.",
    )
    seed: int = 0


class GenerationRequest(ContractModel):
    """Unified generation configuration (PLAN §3.3)."""

    specification: str = Field(min_length=1)
    source_item_id: str | None = Field(
        default=None, description="Dataset item the specification came from (leak filter)."
    )
    model: ModelRef
    prompting: PromptingConfig = Field(default_factory=PromptingConfig)
    agentic: AgenticSettings = Field(default_factory=AgenticSettings)
    decoding: DecodingConfig = Field(default_factory=DecodingConfig)
    exclude_item_ids: list[str] = Field(
        default_factory=list,
        description="Completed server-side with the source item (and near-duplicates, M1). Client "
        "values are kept: they can only shrink the example pool.",
    )


# --------------------------------------------------------------------------------------------------
# Record
# --------------------------------------------------------------------------------------------------


class ExampleSelector(str, Enum):
    RANDOM = "random"
    LEXICAL = "lexical"
    SEMANTIC = "semantic"
    STRUCTURAL = "structural"


class ExampleUsed(ContractModel):
    """An example placed in the prompt (few-shot turn or RAG reference)."""

    item_id: str
    diagram_id: str | None = None
    score: float | None = None
    selector: ExampleSelector
    role: Literal["few_shot", "rag"] = "few_shot"
    rank: int | None = None
    seed: int | None = None


class RenderedPrompt(ContractModel):
    """The prompt exactly as sent: ``messages`` for chat, ``text`` for completion."""

    format: PromptFormat
    messages: list[dict[str, Any]] | None = None
    text: str | None = None
    grammar: str | None = Field(default=None, description="GBNF grammar sent with the request, if any.")


class ThinkingStep(ContractModel):
    type: Literal["thinking"] = "thinking"
    content: str
    timestamp: datetime | None = None


class ToolCallStep(ContractModel):
    type: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime | None = None


class ToolResultStep(ContractModel):
    type: Literal["tool_result"] = "tool_result"
    call_id: str
    name: str
    success: bool = True
    result: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime | None = None


class OutputStep(ContractModel):
    """Intermediate model output (e.g. a draft diagram between tool calls)."""

    type: Literal["output"] = "output"
    content: str
    timestamp: datetime | None = None


TraceStep = Annotated[
    Union[ThinkingStep, ToolCallStep, ToolResultStep, OutputStep], Field(discriminator="type")
]


class Timings(ContractModel):
    started_at: datetime | None = None
    finished_at: datetime | None = None
    total_ms: int | None = None
    time_to_first_token_ms: int | None = None
    retrieval_ms: int | None = None


class TokenUsageInfo(ContractModel):
    """Mirrors ``domains.inference.TokenUsage``."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0


class GenerationRecord(ContractModel):
    """Everything needed to reproduce and display one generation (PLAN M0.4, M5 `generations`)."""

    id: str | None = None
    created_at: datetime | None = None
    config: GenerationRequest = Field(description="The resolved request (after constraints).")
    adjustments: list[Adjustment] = Field(
        default_factory=list, description="Coercions applied by the constraint resolver."
    )
    rendered_prompt: RenderedPrompt | None = None
    examples: list[ExampleUsed] = Field(default_factory=list)
    excluded_item_ids: list[str] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    diagram: str | None = Field(default=None, description="Final extracted PlantUML diagram.")
    raw_output: str | None = None
    best_effort: bool = False
    output_rule: str | None = Field(
        default=None, description="Agentic runs: the rule that chose the final output (see `output_selected`)."
    )
    stop_reason: str | None = None
    generation_info: dict[str, Any] | None = Field(
        default=None, description="What actually served the request (endpoint, model, server metadata)."
    )
    timings: Timings = Field(default_factory=Timings)
    token_usage: TokenUsageInfo = Field(default_factory=TokenUsageInfo)
    code_version: str | None = Field(default=None, description="git sha of the backend.")
    template_hashes: dict[str, str] = Field(default_factory=dict)
    index_version: str | None = Field(default=None, description="Search index version used for RAG.")


class SuggestNameRequest(ContractModel):
    specification: str = Field(min_length=1)
    model: ModelRef | None = None


class SuggestNameResponse(ContractModel):
    name: str


# --------------------------------------------------------------------------------------------------
# SSE stream of POST /v1/generate (Accept: text/event-stream)
# --------------------------------------------------------------------------------------------------
#
# Every event is sent as
#
#     id: <sequence number>
#     event: <type>
#     data: {"type": "<type>", "data": {...}}
#
# The JSON envelope `{type, data}` is the one of the legacy NDJSON stream of `uml_generator.api.app`
# (`POST /v1/diagrams/generate`), and `thinking`, `tool_call`, `tool_result`, `output` and `error` keep
# its `data` fields, so the frontend reducer (`generation-stream.ts`) handles them unchanged.
# Differences from the legacy stream:
# - `messages` is replaced by `status` with `stage = "prompt"` (`data.messages` / `data.prompt_text`);
# - `metadata` and `done` are replaced by the terminal `record` event (full `GenerationRecord`, including
#   token usage and stop reason). A stream always ends with exactly one `record` or `error` event.
# - new `status` stages report the resolved config, the selected examples and the start of generation.
# - `delta` (G13): text as the model generates it (`channel` = thinking | output), coalesced; only a
#   live preview. The `thinking` / `output` events and the record that follow are authoritative.


class StreamEventType(str, Enum):
    STATUS = "status"
    DELTA = "delta"
    THINKING = "thinking"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    OUTPUT = "output"
    RECORD = "record"
    ERROR = "error"


class StatusStage(str, Enum):
    RESOLVED = "resolved"
    """Constraints applied: `data.config` (resolved request), `data.adjustments`, `data.excluded_item_ids`."""
    EXAMPLES = "examples"
    """Examples selected: `data.examples`, `data.excluded_item_ids`."""
    PROMPT = "prompt"
    """Prompt built: `data.messages` (chat; for text, one user message with the prompt) and `data.prompt_text`."""
    GENERATING = "generating"
    """The model call started."""
    OUTPUT_SELECTED = "output_selected"
    """Agentic runs: the final output was chosen; `data.rule` names the rule (M4: `final_answer`,
    `last_valid_evaluated_candidate`, `last_candidate`; in-process tools: the legacy `model_stop` /
    `best_effort_*` sources)."""


class StatusData(ContractModel):
    stage: StatusStage
    message: str
    config: GenerationRequest | None = None
    adjustments: list[Adjustment] | None = None
    examples: list[ExampleUsed] | None = None
    excluded_item_ids: list[str] | None = None
    messages: list[dict[str, Any]] | None = None
    prompt_text: str | None = None
    rule: str | None = Field(default=None, description="`output_selected`: the rule that chose the output.")


class ThinkingData(ContractModel):
    content: str
    kind: Literal["intermediate"] | None = None
    timestamp: str | None = None


class ToolCallContent(ContractModel):
    id: str
    name: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class ToolCallData(ContractModel):
    content: ToolCallContent
    kind: Literal["intermediate"] | None = None
    timestamp: str | None = None


class ToolResultContent(ContractModel):
    callId: str
    name: str
    success: bool = True
    response: Any = None


class ToolResultData(ContractModel):
    content: ToolResultContent
    kind: Literal["intermediate"] | None = None
    timestamp: str | None = None


class OutputData(ContractModel):
    content: str
    kind: Literal["result", "intermediate"] = "result"
    best_effort: bool = False
    source: str | None = None
    duration: int | None = None
    timestamp: str | None = None


class RecordData(ContractModel):
    record: GenerationRecord


class ErrorData(ContractModel):
    error_type: str
    message: str
    detail: Any = None
    status_code: int | None = Field(default=None, description="HTTP status the JSON route would return.")


class StatusEvent(ContractModel):
    type: Literal["status"] = "status"
    data: StatusData


class ThinkingEvent(ContractModel):
    type: Literal["thinking"] = "thinking"
    data: ThinkingData


class DeltaData(ContractModel):
    channel: Literal["thinking", "output"]
    content: str


class DeltaEvent(ContractModel):
    type: Literal["delta"] = "delta"
    data: DeltaData


class ToolCallEvent(ContractModel):
    type: Literal["tool_call"] = "tool_call"
    data: ToolCallData


class ToolResultEvent(ContractModel):
    type: Literal["tool_result"] = "tool_result"
    data: ToolResultData


class OutputEvent(ContractModel):
    type: Literal["output"] = "output"
    data: OutputData


class RecordEvent(ContractModel):
    type: Literal["record"] = "record"
    data: RecordData


class ErrorEvent(ContractModel):
    type: Literal["error"] = "error"
    data: ErrorData


GenerationEvent = Annotated[
    Union[StatusEvent, DeltaEvent, ThinkingEvent, ToolCallEvent, ToolResultEvent, OutputEvent, RecordEvent, ErrorEvent],
    Field(discriminator="type"),
]
"""One SSE event of `POST /v1/generate` (see the comment block above for the wire format)."""
