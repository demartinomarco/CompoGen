"""M6: generation SSE stream invariants the web UI relies on (offline, fake inference client).

Covers the stream envelope (stage order, exactly one terminal event, sequential ids), the agreement between
the status events and the final record, state isolation between consecutive generations on one engine,
dataset references of the examples, and the closing of the model stream when the consumer goes away.
Agentic runs, token streaming and cancellation are deliberately not pinned here.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from m1_prompt_support import TEMPLATE_ROOT
from uml_generator.api.generation_service import GenerationService
from uml_generator.domains.contracts.generation import (
    ErrorEvent,
    GenerationEvent,
    GenerationRecord,
    GenerationRequest,
    RecordEvent,
    StatusEvent,
)
from uml_generator.domains.inference import (
    GenerationMetadata,
    GenerationResult,
    GenerationStreamEvent,
    StopReason,
    TokenUsage,
)
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.generation_executor import AgenticGenerationExecutor
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaChatPromptBuilder, JinjaTextPromptBuilder
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.prompts.retrieval import InProcessExampleRetriever
from uml_generator.services.generation import app as generation_app
from uml_generator.services.generation.engine import GenerationEngine
from uml_generator.storage.dataset_store import get_dataset_store

ITEM_A = "se2_exams_20200904"
ITEM_B = "se2_exams_20210113"
DIAGRAM_A = "@startuml\n[Shop] -- Order_I\n[Client] --( Order_I\n@enduml"
DIAGRAM_B = "@startuml\n[Library] -- Loan_I\n@enduml"
PREFIX = ["resolved", "examples", "prompt", "generating"]
TERMINAL = ("record", "error")


class ScriptedClient(InferenceClient):
    """A fake llama.cpp client whose answer, thoughts and usage can be changed between runs."""

    def __init__(self) -> None:
        self.text = f"```plantuml\n{DIAGRAM_A}\n```"
        self.thoughts: list[str] = ["thinking about run one"]
        self.usage = TokenUsage(input_tokens=100, output_tokens=20, total_tokens=120, reasoning_tokens=8)
        self.stop = StopReason.STOP
        self.calls: list[tuple[Any, Any]] = []

    def generate(self, config, request):
        self.calls.append((config, request))
        return GenerationResult(
            text=self.text, thoughts=list(self.thoughts),
            metadata=GenerationMetadata(stop_reason=self.stop, token_usage=self.usage, raw_finish_reason="stop"),
        )

    def generation_info(self):
        return {"backend": "fake", "served_model": "qwen3.5-9b"}


class EndlessClient(InferenceClient):
    """Streams thinking events until the consumer stops; records whether its stream was closed."""

    def __init__(self) -> None:
        self.closed = False
        self.yielded = 0

    def generate(self, config, request):  # pragma: no cover - only the stream is used
        raise AssertionError("not used")

    def stream_generate(self, config, request) -> Iterator[GenerationStreamEvent]:
        try:
            while True:
                self.yielded += 1
                yield GenerationStreamEvent(type="thinking", data={"content": f"token {self.yielded}"})
        finally:
            self.closed = True


class FailingMidStreamClient(InferenceClient):
    def generate(self, config, request):  # pragma: no cover - only the stream is used
        raise AssertionError("not used")

    def stream_generate(self, config, request) -> Iterator[GenerationStreamEvent]:
        yield GenerationStreamEvent(type="thinking", data={"content": "partial"})
        raise RuntimeError("connection reset by peer")


def make_engine(client: InferenceClient | None) -> GenerationEngine:
    registry = ProviderRegistry(llamacpp_client=client)
    retriever = InProcessExampleRetriever()

    def executor(builder):
        return AgenticGenerationExecutor(
            dataset_store=get_dataset_store(), prompt_builder=builder, provider_registry=registry,
            few_shot_selector=StaticFewShotSelector(), retriever=retriever,
        )

    service = GenerationService(
        text_executor=executor(JinjaTextPromptBuilder(TEMPLATE_ROOT / "completion.md.jinja",
                                                      TEMPLATE_ROOT / "grammar.gbnf")),
        chat_executor=executor(JinjaChatPromptBuilder(TEMPLATE_ROOT / "chat.jsonl.jinja",
                                                      TEMPLATE_ROOT / "grammar.gbnf")),
        provider_registry=registry,
    )
    return GenerationEngine(service_factory=lambda: service)


def spec(item_id: str) -> str:
    return next(i for i in get_dataset_store().values() if i.make_item_id() == item_id).specification_text


def request(item_id: str | None = ITEM_A, specification: str | None = None, **prompting) -> GenerationRequest:
    body: dict[str, Any] = {
        "specification": specification or spec(item_id),
        "model": {"host": "llamacpp", "model": "qwen3.5-9b"},
        "prompting": prompting,
        "decoding": {"seed": 21, "max_tokens": 2048},
    }
    if item_id is not None:
        body["source_item_id"] = item_id
    return GenerationRequest.model_validate(body)


def run(engine: GenerationEngine, req: GenerationRequest) -> list[GenerationEvent]:
    return list(engine.run(engine.resolve(req)))


def record_of(events: list[GenerationEvent]) -> GenerationRecord:
    assert isinstance(events[-1], RecordEvent), events[-1]
    return events[-1].data.record


def status(events: list[GenerationEvent], stage: str) -> StatusEvent:
    return next(e for e in events if isinstance(e, StatusEvent) and e.data.stage.value == stage)


def assert_envelope(events: list[GenerationEvent]) -> None:
    """status prefix in order, then exactly one terminal event, which is the last one."""
    types = [e.type for e in events]
    assert sum(t in TERMINAL for t in types) == 1, types
    assert types[-1] in TERMINAL, types
    stages = [e.data.stage.value for e in events if isinstance(e, StatusEvent)]
    if types[-1] == "record":
        assert stages[:4] == PREFIX, stages
        first_model_event = next(i for i, e in enumerate(events) if not isinstance(e, StatusEvent))
        assert all(isinstance(e, StatusEvent) for e in events[:first_model_event])
        assert first_model_event >= 4
    else:
        assert stages[0] == "resolved"


# --- envelope ---------------------------------------------------------------------------------------


CONFIGS = {
    "plain": {},
    "few_shot": {"few_shot": {"enabled": True, "k": 2}},
    "rag": {"rag": {"enabled": True, "k": 2, "mode": "lexical"}},
    "few_shot_cot": {"few_shot": {"enabled": True, "k": 1}, "cot": {"enabled": True}},
    "text": {"format": "text", "few_shot": {"enabled": True, "k": 1}},
}


@pytest.mark.parametrize("name", list(CONFIGS))
def test_stream_envelope_for_non_agentic_configurations(name: str) -> None:
    events = run(make_engine(ScriptedClient()), request(**CONFIGS[name]))
    assert_envelope(events)
    record = record_of(events)
    assert record.diagram == DIAGRAM_A


@pytest.mark.parametrize("client", [FailingMidStreamClient(), None], ids=["mid_stream_failure", "no_client"])
def test_failing_streams_end_with_exactly_one_error_after_the_partial_events(client) -> None:
    events = run(make_engine(client), request(few_shot={"enabled": True, "k": 1}))
    assert_envelope(events)
    assert isinstance(events[-1], ErrorEvent) and "record" not in [e.type for e in events]
    assert events[-1].data.status_code == (502 if client is not None else 503)
    if client is not None:
        assert "thinking" in [e.type for e in events]  # partial output is still delivered before the error


def test_prompt_preparation_failure_is_one_error_after_the_resolved_status(monkeypatch) -> None:
    engine = make_engine(ScriptedClient())

    def broken(*_args, **_kwargs):
        raise ValueError("no examples for this item")

    monkeypatch.setattr(engine.service, "prepare", broken)
    events = run(engine, request())
    assert [e.type for e in events] == ["status", "error"]
    assert events[0].data.stage.value == "resolved"
    assert events[1].data.status_code == 422 and events[1].data.message == "no examples for this item"


def test_sse_frames_have_sequential_ids_and_matching_event_names() -> None:
    generation_app.app.dependency_overrides[generation_app.get_engine] = lambda: make_engine(ScriptedClient())
    try:
        body = request(few_shot={"enabled": True, "k": 1}).model_dump(mode="json", exclude_unset=True)
        response = TestClient(generation_app.app).post("/v1/generate", json=body,
                                                       headers={"accept": "text/event-stream"})
    finally:
        generation_app.app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["cache-control"].startswith("no-cache")
    frames = [dict(line.split(": ", 1) for line in f.splitlines()) for f in response.text.strip().split("\n\n")]
    assert [int(f["id"]) for f in frames] == list(range(1, len(frames) + 1))
    adapter = TypeAdapter(GenerationEvent)
    events = [adapter.validate_python(json.loads(f["data"])) for f in frames]
    assert [f["event"] for f in frames] == [e.type for e in events]
    assert_envelope(events)


def test_json_route_and_sse_record_agree() -> None:
    generation_app.app.dependency_overrides[generation_app.get_engine] = lambda: make_engine(ScriptedClient())
    try:
        client = TestClient(generation_app.app)
        body = request(rag={"enabled": True, "k": 2, "mode": "lexical"}).model_dump(mode="json", exclude_unset=True)
        plain = GenerationRecord.model_validate(client.post("/v1/generate", json=body).json())
        sse = client.post("/v1/generate", json=body, headers={"accept": "text/event-stream"}).text
    finally:
        generation_app.app.dependency_overrides.clear()
    last = json.loads(sse.strip().split("\n\n")[-1].split("data: ", 1)[1])
    streamed = GenerationRecord.model_validate(last["data"]["record"])
    volatile = {"id", "created_at", "timings"}
    assert plain.model_dump(mode="json", exclude=volatile) == streamed.model_dump(mode="json", exclude=volatile)
    assert plain.id != streamed.id


# --- status events agree with the record -------------------------------------------------------------


def test_resolved_status_reports_the_adjustments_and_config_of_the_record() -> None:
    # few_shot enabled with k = 0 is coerced off (rule few_shot_k_zero)
    events = run(make_engine(ScriptedClient()), request(few_shot={"enabled": True, "k": 0}))
    record = record_of(events)
    resolved = status(events, "resolved").data
    assert "few_shot_k_zero" in {a.rule for a in resolved.adjustments}
    assert resolved.adjustments == record.adjustments
    assert resolved.config == record.config and record.config.prompting.few_shot.enabled is False
    assert resolved.excluded_item_ids == record.config.exclude_item_ids


def test_resolved_status_has_no_adjustments_for_a_clean_request() -> None:
    events = run(make_engine(ScriptedClient()), request(few_shot={"enabled": True, "k": 2}))
    assert status(events, "resolved").data.adjustments == [] == record_of(events).adjustments


@pytest.mark.parametrize(("prompting", "role", "k"), [
    ({"few_shot": {"enabled": True, "k": 2}}, "few_shot", 2),
    ({"rag": {"enabled": True, "k": 3, "mode": "lexical"}}, "rag", 3),
])
def test_examples_status_matches_the_record_and_references_real_dataset_diagrams(prompting, role, k) -> None:
    events = run(make_engine(ScriptedClient()), request(**prompting))
    record = record_of(events)
    examples = status(events, "examples").data
    assert examples.examples == record.examples
    assert examples.excluded_item_ids == record.excluded_item_ids
    assert ITEM_A in record.excluded_item_ids

    by_id = {i.make_item_id(): i for i in get_dataset_store().values()}
    assert [(e.role, e.rank) for e in record.examples] == [(role, rank) for rank in range(1, k + 1)]
    for example in record.examples:
        item = by_id[example.item_id]  # a real dataset item...
        diagram = next(d for d in item.diagrams if d.make_diagram_id() == example.diagram_id)
        assert diagram.tag == "base"  # ...and one of its reference (base) diagrams
        assert example.item_id not in record.excluded_item_ids


def test_prompt_status_carries_the_rendered_prompt_of_the_record() -> None:
    events = run(make_engine(ScriptedClient()), request(few_shot={"enabled": True, "k": 1}))
    record = record_of(events)
    assert status(events, "prompt").data.messages == record.rendered_prompt.messages
    text_events = run(make_engine(ScriptedClient()), request(format="text"))
    text_record = record_of(text_events)
    assert text_record.rendered_prompt.text and text_record.rendered_prompt.messages is None
    assert status(text_events, "prompt").data.prompt_text == text_record.rendered_prompt.text


# --- isolation between consecutive generations on one engine -----------------------------------------


def test_consecutive_generations_do_not_share_state() -> None:
    client = ScriptedClient()
    engine = make_engine(client)

    first = record_of(run(engine, request(ITEM_A, few_shot={"enabled": True, "k": 2}, cot={"enabled": True})))
    assert first.examples and [s.type for s in first.trace] == ["thinking"]
    assert ITEM_A in first.excluded_item_ids

    client.text, client.thoughts = f"```plantuml\n{DIAGRAM_B}\n```", []
    client.usage, client.stop = TokenUsage(input_tokens=7, output_tokens=3, total_tokens=10), StopReason.MAX_TOKENS
    free_text = "A tiny vending machine: customers insert coins and pick a snack; an operator refills it."
    second = record_of(run(engine, request(None, specification=free_text)))

    assert second.id != first.id
    assert second.examples == [] and second.trace == [] and second.excluded_item_ids == []
    assert second.config.source_item_id is None and second.config.exclude_item_ids == []
    assert second.diagram == DIAGRAM_B and DIAGRAM_B in second.raw_output and "Shop" not in second.raw_output
    assert second.token_usage.total_tokens == 10 and not second.token_usage.reasoning_tokens
    assert second.stop_reason == "max_tokens" and second.adjustments == []
    assert [m["role"] for m in second.rendered_prompt.messages] == ["system", "user"]
    assert "## Example" not in json.dumps(second.rendered_prompt.messages)

    # The first record was not mutated by the second run.
    assert first.examples and first.diagram == DIAGRAM_A and first.token_usage.total_tokens == 120


def test_leak_filter_of_one_run_does_not_carry_over_to_the_next() -> None:
    engine = make_engine(ScriptedClient())
    rag = {"rag": {"enabled": True, "k": 3, "mode": "lexical"}}
    first = record_of(run(engine, request(ITEM_A, **rag)))
    second = record_of(run(engine, request(ITEM_B, **rag)))
    assert ITEM_A in first.excluded_item_ids and ITEM_B not in first.excluded_item_ids
    assert ITEM_B in second.excluded_item_ids and ITEM_A not in second.excluded_item_ids
    assert ITEM_B not in {e.item_id for e in second.examples}


def test_failed_generation_does_not_poison_the_next_one() -> None:
    client = ScriptedClient()
    engine = make_engine(client)
    calls: list[int] = []
    original = client.generate

    def flaky(config, req):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return original(config, req)

    client.generate = flaky  # type: ignore[method-assign]
    assert isinstance(run(engine, request())[-1], ErrorEvent)
    events = run(engine, request())
    assert_envelope(events)
    assert record_of(events).diagram == DIAGRAM_A


# --- consumer goes away ---------------------------------------------------------------------------------


def test_closing_the_event_stream_closes_the_model_stream() -> None:
    client = EndlessClient()
    engine = make_engine(client)
    stream = engine.run(engine.resolve(request()))
    seen = []
    for event in stream:
        seen.append(event.type)
        if event.type == "thinking":
            break
    assert seen[:4] == ["status"] * 4 and not client.closed
    stream.close()  # what Starlette does when the client disconnects
    assert client.closed
    assert client.yielded == 1


def test_closing_the_stream_before_generation_never_calls_the_model() -> None:
    client = ScriptedClient()
    engine = make_engine(client)
    stream = engine.run(engine.resolve(request()))
    assert next(stream).data.stage.value == "resolved"
    stream.close()
    assert client.calls == []
