"""Generation pipeline of the generation service (PLAN M1).

``GenerationEngine.resolve`` validates a ``GenerationRequest`` against the §3.5 constraints, applies the
leak filter and maps the result onto the executor inputs (``ModelConfig`` + ``PromptingOptions``).
``GenerationEngine.run`` selects examples, builds the prompt, runs the existing executor
(``GenerationService`` / ``AgenticGenerationExecutor``) and yields the SSE events of
``domains.contracts.generation`` (``status`` … ``record`` | ``error``). ``collect`` turns the events into
the final ``GenerationRecord`` for the JSON route.

No model weights are loaded here (PLAN rule 10): inference goes through the remote clients.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace as dataclass_replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from uml_generator.domains.capabilities import ModelCatalog, ModelRole, get_catalog
from uml_generator.domains.config_mapping import to_model_config, to_prompting_options
from uml_generator.domains.constraints import ConstraintViolationError, validate_or_raise
from uml_generator.domains.contracts.generation import (
    ErrorData,
    ErrorEvent,
    ExampleSelector,
    ExampleUsed,
    GenerationEvent,
    GenerationRecord,
    GenerationRequest,
    OutputData,
    OutputEvent,
    OutputStep,
    RecordData,
    RecordEvent,
    RenderedPrompt,
    StatusData,
    StatusEvent,
    StatusStage,
    SuggestNameRequest,
    ThinkingData,
    DeltaData,
    DeltaEvent,
    ThinkingEvent,
    ThinkingStep,
    Timings,
    TokenUsageInfo,
    ToolCallContent,
    ToolCallData,
    ToolCallEvent,
    ToolCallStep,
    ToolResultContent,
    ToolResultData,
    ToolResultEvent,
    ToolResultStep,
)
from uml_generator.domains.contracts.issues import Adjustment, Violation
from uml_generator.domains.inference import (
    ChatMessage,
    GenerationMetadata,
    GenerationStreamEvent,
    PromptRequest,
)
from uml_generator.domains.models import (
    GeminiParams,
    LlamaCPPParams,
    MistralParams,
    ModelConfig,
    ModelHost,
    OpenAIParams,
    PromptFormat,
    PromptingOptions,
    TaskType,
)
from uml_generator.domains.reference_guard import MESSAGE as REFERENCE_MESSAGE
from uml_generator.domains.reference_guard import RULE_ID as REFERENCE_RULE_ID
from uml_generator.domains.reference_guard import reference_matches_excluded
from uml_generator.env import redact  # noqa: F401 (re-exported)
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.inference.prompt_serialization import prompt_request_as_dict
from uml_generator.prompts.few_shot import ExampleReference
from uml_generator.prompts.leak_filter import compute_exclusions

logger = logging.getLogger(__name__)

CODE_VERSION_VARIABLE = "COMPOGEN_CODE_VERSION"
GENERATION_INFO_HIDDEN_KEYS = frozenset({"base_url", "api_key"})
"""Never put into records: they are returned to browsers and stored (endpoint URLs are deployment secrets)."""

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
_OPEN_THINK_RE = re.compile(r"^.*?</think>", re.DOTALL)
_FENCED_PLANTUML_RE = re.compile(r"```plantuml\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_FENCED_RE = re.compile(r"```[a-zA-Z]*\s*(.*?)```", re.DOTALL)


class GenerationFailed(RuntimeError):
    """Raised by ``collect`` when the stream ended with an ``error`` event."""

    def __init__(self, error: ErrorData):
        self.error = error
        super().__init__(error.message)


@dataclass(frozen=True)
class ResolvedGeneration:
    """A validated request and the executor inputs derived from it."""

    request: GenerationRequest
    adjustments: list[Adjustment]
    config: ModelConfig
    options: PromptingOptions
    near_duplicates: dict[str, float] = field(default_factory=dict)


# --------------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------------


def strip_thinking(text: str) -> str:
    """Removes ``<think>…</think>`` blocks (and a dangling reasoning prefix ending in ``</think>``)."""
    text = _THINK_RE.sub("", text or "")
    if "</think>" in text:
        text = _OPEN_THINK_RE.sub("", text, count=1)
    return text.strip()


def extract_diagram(text: str) -> str:
    """The final diagram of a model answer: thinking stripped, the last fenced PlantUML block (or the
    ``@startuml … @enduml`` block, or the whole answer)."""
    cleaned = strip_thinking(text)
    blocks = _FENCED_PLANTUML_RE.findall(cleaned) or _FENCED_RE.findall(cleaned)
    if blocks:
        return blocks[-1].strip()
    return PlantUMLExtractor.extract(cleaned)


@lru_cache(maxsize=1)
def code_version() -> str | None:
    """``COMPOGEN_CODE_VERSION`` (set in images), else the git sha of the checkout, else None."""
    configured = os.environ.get(CODE_VERSION_VARIABLE)
    if configured:
        return configured
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    sha = result.stdout.strip()
    return sha if result.returncode == 0 and sha else None


def template_hashes(prompt_builder: Any) -> dict[str, str]:
    """sha256 of the prompt template, the macros and the grammar used by ``prompt_builder``."""
    template_path = getattr(prompt_builder, "template_path", None)
    if template_path is None:
        return {}
    template_path = Path(template_path)
    files = [template_path, template_path.parent / "base.jinja"]
    grammar_path = getattr(prompt_builder, "grammar_path", None)
    if grammar_path is not None:
        files.append(Path(grammar_path))
    hashes: dict[str, str] = {}
    for path in files:
        if path.is_file():
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def public_generation_info(info: dict[str, Any] | None) -> dict[str, Any] | None:
    if info is None:
        return None
    return {key: value for key, value in info.items() if key not in GENERATION_INFO_HIDDEN_KEYS}


def _selector(example: ExampleReference) -> ExampleSelector:
    try:
        return ExampleSelector(example.selector or "random")
    except ValueError:
        return ExampleSelector.RANDOM


def examples_used(few_shot: list[ExampleReference], rag: list[ExampleReference]) -> list[ExampleUsed]:
    used: list[ExampleUsed] = []
    for role, examples in (("few_shot", few_shot), ("rag", rag)):
        for rank, example in enumerate(examples, start=1):
            used.append(
                ExampleUsed(
                    item_id=example.item_id or "",
                    diagram_id=example.diagram_id,
                    score=example.score,
                    selector=_selector(example),
                    role=role,  # type: ignore[arg-type]
                    rank=rank,
                    seed=example.seed,
                )
            )
    return used


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _str_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


def _kind(value: Any) -> str | None:
    return "intermediate" if value == "intermediate" else None


# --------------------------------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------------------------------


@dataclass
class GenerationEngine:
    """Runs ``GenerationRequest``s on the existing generation machinery.

    Attributes:
        service_factory: Creates the ``GenerationService`` (executors + provider registry) on first use.
        catalog: The model catalog (for the constraint resolver and the default models).
    """

    service_factory: Callable[[], Any]
    catalog: Callable[[], ModelCatalog] = get_catalog
    _service: Any = field(default=None, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    @classmethod
    def create_default(cls) -> "GenerationEngine":
        def factory() -> Any:
            from uml_generator.api.generation_service import GenerationService

            return GenerationService.create_default()

        return cls(service_factory=factory)

    @property
    def service(self) -> Any:
        with self._lock:
            if self._service is None:
                self._service = self.service_factory()
            return self._service

    # --- resolve ---------------------------------------------------------------------------------

    def resolve(
        self, request: GenerationRequest, catalog: ModelCatalog | None = None
    ) -> ResolvedGeneration:
        """Constraints (§3.5), leak filter (§2.4) and mapping to the executor inputs.

        Raises:
            ConstraintViolationError: On any violation (422).
        """
        catalog = catalog if catalog is not None else self.catalog()
        # cot_requires_chat is one of the constraints; source_item_known (below) needs the dataset store.
        resolved, adjustments = validate_or_raise(request, catalog)

        exclusions = compute_exclusions(
            resolved.specification,
            source_item_id=resolved.source_item_id,
            extra=resolved.exclude_item_ids,
        )
        resolved.exclude_item_ids = list(exclusions.item_ids)
        # The agent's user reference must not be a (near-)copy of an excluded item's diagram (no leaks).
        # Without agentic mode the reference is not used (to_prompting_options drops it): no check.
        if resolved.agentic.enabled and reference_matches_excluded(
                resolved.agentic.reference_diagram, resolved.exclude_item_ids):
            raise ConstraintViolationError(
                [Violation(rule=REFERENCE_RULE_ID, field="agentic.reference_diagram", message=REFERENCE_MESSAGE)],
                adjustments,
            )

        caps = catalog.find(resolved.model.host, resolved.model.model)
        embedding_model = None
        if resolved.agentic.enabled:
            default = catalog.default(ModelRole.EMBEDDING)
            embedding_model = default.model if default is not None else None
        try:
            config = to_model_config(
                resolved,
                embedding_model=embedding_model,
                context_size=caps.context_size if caps is not None else None,
            )
        except ValueError as exc:
            raise ConstraintViolationError(
                [Violation(rule="source_item_known", field="source_item_id", message=str(exc))],
                adjustments,
            ) from exc
        return ResolvedGeneration(
            request=resolved,
            adjustments=adjustments,
            config=config,
            options=to_prompting_options(resolved),
            near_duplicates=exclusions.near_duplicates,
        )

    # --- run -------------------------------------------------------------------------------------

    def run(self, resolved: ResolvedGeneration) -> Iterator[GenerationEvent]:
        """Yields the SSE events of one generation; always ends with exactly one ``record`` or ``error``
        event, also when building the record fails unexpectedly."""
        events = self._run(resolved)
        try:
            for event in events:
                yield event
                if isinstance(event, (RecordEvent, ErrorEvent)):
                    return
        except Exception as exc:  # noqa: BLE001 - reported as an error event
            logger.warning("Generation pipeline failed: %s", type(exc).__name__)
            yield self._error(exc, 500)
        finally:
            events.close()  # also on client disconnect (GeneratorExit): closes the model stream

    def _run(self, resolved: ResolvedGeneration) -> Iterator[GenerationEvent]:
        started_at = _now()
        t0 = time.perf_counter()
        request, config, options = resolved.request, resolved.config, resolved.options
        record_id = uuid.uuid4().hex
        # The record id doubles as the session id of the agentic MCP tools (hidden context, M4).
        options = dataclass_replace(options, session_id=record_id)

        yield StatusEvent(data=StatusData(
            stage=StatusStage.RESOLVED,
            message="Configuration resolved",
            config=request,
            adjustments=resolved.adjustments,
            excluded_item_ids=list(request.exclude_item_ids),
        ))

        try:
            service = self.service
            prepared = service.prepare(config, options)
        except Exception as exc:  # noqa: BLE001 - reported as an error event
            logger.warning("Prompt preparation failed: %s", type(exc).__name__)
            yield self._error(exc, 422 if isinstance(exc, (KeyError, ValueError)) else 502)
            return

        examples = examples_used(prepared.few_shot_examples, prepared.rag_examples)
        excluded = list(dict.fromkeys([*request.exclude_item_ids, *prepared.excluded_item_ids]))
        yield StatusEvent(data=StatusData(
            stage=StatusStage.EXAMPLES,
            message=f"{len(examples)} example(s) selected",
            examples=examples,
            excluded_item_ids=excluded,
        ))

        prompt_request: PromptRequest = prepared.request
        prompt_format = config.prompt_format
        grammar = None
        if config.llamacpp is not None and config.llamacpp.grammar_constrained_generation:
            grammar_path = config.llamacpp.grammar_path
            if grammar_path and Path(grammar_path).is_file():
                grammar = Path(grammar_path).read_text(encoding="utf-8")
        rendered = RenderedPrompt(
            format=prompt_format,
            messages=prompt_request_as_dict(prompt_request)["messages"]
            if prompt_request.messages is not None else None,
            text=prompt_request.prompt_text,
            grammar=grammar,
        )
        yield StatusEvent(data=StatusData(
            stage=StatusStage.PROMPT,
            message="Prompt built",
            messages=prompt_request_as_dict(prompt_request)["messages"],
            prompt_text=prompt_request.prompt_text,
        ))
        yield StatusEvent(data=StatusData(stage=StatusStage.GENERATING, message="Generating"))

        trace: list[Any] = []
        final: OutputData | None = None
        metadata = GenerationMetadata()
        stream_info: dict[str, Any] | None = None
        first_token_ms: int | None = None
        generation_t0 = time.perf_counter()
        try:
            for raw in service.stream_generate(config, options, prepared):
                event = self._convert(raw)
                if raw.type == "metadata":
                    value = raw.data.get("metadata")
                    if isinstance(value, GenerationMetadata):
                        metadata = value
                    if isinstance(raw.data.get("generation_info"), dict):
                        stream_info = raw.data["generation_info"]
                    continue
                if event is None:
                    continue
                if first_token_ms is None:
                    first_token_ms = int((time.perf_counter() - generation_t0) * 1000)
                if isinstance(event, ThinkingEvent):
                    trace.append(ThinkingStep(content=event.data.content))
                elif isinstance(event, ToolCallEvent):
                    c = event.data.content
                    trace.append(ToolCallStep(id=c.id, name=c.name, arguments=c.parameters))
                elif isinstance(event, ToolResultEvent):
                    c = event.data.content
                    result = c.response if isinstance(c.response, dict) else {"value": c.response}
                    trace.append(ToolResultStep(call_id=c.callId, name=c.name, success=c.success, result=result))
                elif isinstance(event, OutputEvent):
                    if event.data.kind == "result":
                        final = event.data
                    else:
                        trace.append(OutputStep(content=event.data.content))
                yield event
        except Exception as exc:  # noqa: BLE001 - reported as an error event
            logger.warning("Generation failed: %s", type(exc).__name__)
            status = 503 if "No inference client registered" in str(exc) else 502
            yield self._error(exc, status)
            return

        # Per-request info from the stream; the shared client's own value is only a fallback.
        try:
            if stream_info is None:
                stream_info = service.provider_registry.get_client(config).generation_info()
            info = public_generation_info(stream_info)
        except Exception:  # noqa: BLE001 - optional information
            info = None

        output_rule = final.source if final is not None and request.agentic.enabled else None
        if output_rule:
            yield StatusEvent(data=StatusData(
                stage=StatusStage.OUTPUT_SELECTED, message=f"Output selected: {output_rule}", rule=output_rule,
            ))
        raw_output = final.content if final is not None else ""
        finished_at = _now()
        usage = metadata.token_usage
        record = GenerationRecord(
            id=record_id,
            created_at=finished_at,
            config=request,
            adjustments=resolved.adjustments,
            rendered_prompt=rendered,
            examples=examples,
            excluded_item_ids=excluded,
            trace=trace,
            diagram=extract_diagram(raw_output) if raw_output else None,
            raw_output=raw_output,
            best_effort=final.best_effort if final is not None else True,
            output_rule=output_rule,
            stop_reason=metadata.stop_reason.value,
            generation_info=info,
            timings=Timings(
                started_at=started_at,
                finished_at=finished_at,
                total_ms=int((time.perf_counter() - t0) * 1000),
                time_to_first_token_ms=first_token_ms,
                retrieval_ms=prepared.retrieval_ms,
            ),
            token_usage=TokenUsageInfo(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                total_tokens=usage.total_tokens,
                reasoning_tokens=usage.reasoning_tokens,
            ),
            code_version=code_version(),
            template_hashes=template_hashes(service.prompt_builder(config)),
            index_version=prepared.index_version,
        )
        yield RecordEvent(data=RecordData(record=record))

    @staticmethod
    def _error(exc: Exception, status_code: int) -> ErrorEvent:
        message = redact(str(exc)) or type(exc).__name__
        return ErrorEvent(data=ErrorData(
            error_type=type(exc).__name__, message=message[:500], status_code=status_code
        ))

    @staticmethod
    def _convert(event: GenerationStreamEvent) -> GenerationEvent | None:
        data = event.data
        if event.type == "delta":
            channel = "thinking" if data.get("channel") == "thinking" else "output"
            return DeltaEvent(data=DeltaData(channel=channel, content=str(data.get("content") or "")))
        if event.type == "thinking":
            return ThinkingEvent(data=ThinkingData(
                content=str(data.get("content") or ""),
                kind=_kind(data.get("kind")),  # type: ignore[arg-type]
                timestamp=_str_or_none(data.get("timestamp")),
            ))
        if event.type == "tool_call":
            content = data.get("content") or {}
            return ToolCallEvent(data=ToolCallData(
                content=ToolCallContent(
                    id=str(content.get("id", "")),
                    name=str(content.get("name", "")),
                    parameters=dict(content.get("parameters") or content.get("arguments") or {}),
                ),
                kind=_kind(data.get("kind")),  # type: ignore[arg-type]
                timestamp=_str_or_none(data.get("timestamp")),
            ))
        if event.type == "tool_result":
            content = data.get("content") or {}
            return ToolResultEvent(data=ToolResultData(
                content=ToolResultContent(
                    callId=str(content.get("callId", content.get("call_id", ""))),
                    name=str(content.get("name", "")),
                    success=bool(content.get("success", False)),
                    response=content.get("response", content.get("content")),
                ),
                kind=_kind(data.get("kind")),  # type: ignore[arg-type]
                timestamp=_str_or_none(data.get("timestamp")),
            ))
        if event.type == "output":
            duration = data.get("duration")
            return OutputEvent(data=OutputData(
                content=str(data.get("content") or ""),
                kind="result" if data.get("kind") == "result" else "intermediate",
                best_effort=bool(data.get("best_effort", False)),
                source=_str_or_none(data.get("source")),
                duration=int(duration) if isinstance(duration, (int, float)) else None,
                timestamp=_str_or_none(data.get("timestamp")),
            ))
        return None  # messages (reported as status/prompt), metadata, done, error

    @staticmethod
    def collect(events: Iterator[GenerationEvent]) -> GenerationRecord:
        """Consumes a ``run`` stream and returns its record.

        Raises:
            GenerationFailed: If the stream ended with an ``error`` event.
        """
        for event in events:
            if isinstance(event, RecordEvent):
                return event.data.record
            if isinstance(event, ErrorEvent):
                raise GenerationFailed(event.data)
        raise GenerationFailed(ErrorData(error_type="RuntimeError", message="Empty generation stream.",
                                         status_code=502))

    def generate(self, request: GenerationRequest, catalog: ModelCatalog | None = None) -> GenerationRecord:
        return self.collect(self.run(self.resolve(request, catalog)))

    # --- name suggestion ---------------------------------------------------------------------------

    def suggest_name(self, body: SuggestNameRequest, catalog: ModelCatalog | None = None) -> str:
        """Asks an LLM for a short title of the specification (default: the catalog's generation model).

        Raises:
            ConstraintViolationError: Unknown model (422).
            LookupError: No model available (503).
        """
        catalog = catalog if catalog is not None else self.catalog()
        if body.model is not None:
            host, model = body.model.host, body.model.model
        else:
            default = catalog.default(ModelRole.GENERATION)
            if default is None or default.model is None or default.model_host is None:
                raise LookupError("No default generation model is available.")
            host, model = default.model_host, default.model
        caps = catalog.find(host, model)
        if caps is None or not caps.can_generate:
            raise ConstraintViolationError([Violation(
                rule="model_known", field="model.model", message=f"Unknown model {model!r} for host {host.value!r}."
            )])
        config = name_suggestion_config(host, model, chat=caps.supports_chat)
        request = name_suggestion_prompt(body.specification, chat=caps.supports_chat)
        client = self.service.provider_registry.get_client(config)
        result = client.generate(config, request)
        return clean_name(result.text, body.specification)


NAME_MAX_CHARS = 80
_NAME_SPEC_MAX_CHARS = 6000
_NAME_INSTRUCTION = (
    "Propose a short, descriptive title (at most 6 words) for the software system described by the "
    "following specification. Answer with the title only, without quotes or punctuation at the end."
)


def name_suggestion_config(host: ModelHost, model: str, *, chat: bool = True) -> ModelConfig:
    """A small, thinking-free generation config for name suggestion."""
    llamacpp = gemini = openai = mistral = None
    if host == ModelHost.LLAMACPP:
        llamacpp = LlamaCPPParams(
            temperature=0.2, max_new_tokens=32, enable_thinking=False, preserve_thinking=False,
            server_reasoning_format="deepseek", parse_tool_calls=False,
        )
    elif host == ModelHost.GEMINI:
        gemini = GeminiParams(temperature=0.2)
    elif host == ModelHost.OPENAI:
        openai = OpenAIParams(temperature=0.2)
    elif host == ModelHost.MISTRAL:
        mistral = MistralParams(temperature=0.2)
    return ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=PromptFormat.CHAT if chat else PromptFormat.TEXT,
        model_host=host,
        model=model,
        few_shot_k=0,
        grammar_prompting=False,
        dataset_item="",
        seed=0,
        supports_system_prompt=False,
        llamacpp=llamacpp,
        gemini=gemini,
        openai=openai,
        mistral=mistral,
    )


def name_suggestion_prompt(specification: str, *, chat: bool = True) -> PromptRequest:
    spec = specification.strip()[:_NAME_SPEC_MAX_CHARS]
    if chat:
        return PromptRequest(messages=[ChatMessage(role="user", content=f"{_NAME_INSTRUCTION}\n\n{spec}")])
    return PromptRequest(prompt_text=f"{_NAME_INSTRUCTION}\n\nSpecification:\n{spec}\n\nTitle:")


def clean_name(text: str, specification: str) -> str:
    """First line of the answer without thinking, markdown, quotes and a ``Title:`` prefix."""
    cleaned = strip_thinking(text or "")
    line = next((part.strip() for part in cleaned.splitlines() if part.strip()), "")
    line = re.sub(r"^(title|name)\s*:\s*", "", line, flags=re.IGNORECASE)
    quotes = " \t#*`_\"'“”‘’"
    line = line.strip(quotes).rstrip(".").strip(quotes)
    line = re.sub(r"\s+", " ", line)
    if not line:
        words = re.findall(r"\w+", specification)[:6]
        line = " ".join(words) or "Untitled system"
    return line[:NAME_MAX_CHARS].strip()
