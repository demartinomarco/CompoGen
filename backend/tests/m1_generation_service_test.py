"""Generation service (M1): /v1/generate (JSON + SSE) and /v1/suggest-name with a mocked inference client."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from m1_prompt_support import TEMPLATE_ROOT
from uml_generator.api.generation_service import GenerationService
from uml_generator.domains.capabilities import get_catalog
from uml_generator.domains.contracts.generation import GenerationEvent, GenerationRecord
from uml_generator.domains.inference import GenerationMetadata, GenerationResult, StopReason, TokenUsage
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.generation_executor import AgenticGenerationExecutor
from uml_generator.inference.provider_registry import ProviderRegistry
from uml_generator.prompts.builders import JinjaChatPromptBuilder, JinjaTextPromptBuilder
from uml_generator.prompts.few_shot import StaticFewShotSelector
from uml_generator.prompts.retrieval import InProcessExampleRetriever
from uml_generator.services.generation import app as generation_app
from uml_generator.services.generation.engine import (
    GenerationEngine,
    clean_name,
    extract_diagram,
)
from uml_generator.storage.dataset_store import get_dataset_store

ITEM = "se2_exams_20200904"
DIAGRAM = "@startuml\n[Shop] -- Order_I\n[Client] --( Order_I\n@enduml"
ANSWER = f"<think>leaked</think>Here it is:\n```plantuml\n{DIAGRAM}\n```"


class FakeClient(InferenceClient):
    def __init__(self, text: str = ANSWER, error: Exception | None = None) -> None:
        self.text, self.error = text, error
        self.calls = []

    def generate(self, config, request):
        self.calls.append((config, request))
        if self.error is not None:
            raise self.error
        return GenerationResult(
            text=self.text,
            thoughts=["I consider the shop and its clients."],
            metadata=GenerationMetadata(
                stop_reason=StopReason.STOP,
                token_usage=TokenUsage(input_tokens=100, output_tokens=20, total_tokens=120, reasoning_tokens=8),
                raw_finish_reason="stop",
            ),
        )

    def generation_info(self):
        return {"backend": "fake", "base_url": "http://secret-host:1234/v1", "served_model": "qwen3.5-9b"}


def make_engine(client: FakeClient | None) -> GenerationEngine:
    registry = ProviderRegistry(llamacpp_client=client)
    retriever = InProcessExampleRetriever()

    def executor(builder):
        return AgenticGenerationExecutor(
            dataset_store=get_dataset_store(), prompt_builder=builder, provider_registry=registry,
            few_shot_selector=StaticFewShotSelector(), retriever=retriever,
        )

    service = GenerationService(
        text_executor=executor(JinjaTextPromptBuilder(TEMPLATE_ROOT / "completion.md.jinja", TEMPLATE_ROOT / "grammar.gbnf")),
        chat_executor=executor(JinjaChatPromptBuilder(TEMPLATE_ROOT / "chat.jsonl.jinja", TEMPLATE_ROOT / "grammar.gbnf")),
        provider_registry=registry,
    )
    return GenerationEngine(service_factory=lambda: service)


@pytest.fixture
def fake() -> FakeClient:
    return FakeClient()


@pytest.fixture
def client(fake):
    generation_app.app.dependency_overrides[generation_app.get_engine] = lambda: make_engine(fake)
    yield TestClient(generation_app.app)
    generation_app.app.dependency_overrides.clear()


def spec(item_id: str = ITEM) -> str:
    return next(i for i in get_dataset_store().values() if i.make_item_id() == item_id).specification_text


def payload(**prompting) -> dict:
    return {
        "specification": spec(),
        "source_item_id": ITEM,
        "model": {"host": "llamacpp", "model": "qwen3.5-9b"},
        "prompting": prompting,
        "decoding": {"seed": 21, "max_tokens": 2048},
    }


def sse_events(text: str) -> list:
    adapter = TypeAdapter(GenerationEvent)
    events = []
    for frame in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in frame.splitlines())
        event = adapter.validate_python(json.loads(lines["data"]))
        assert lines["event"] == event.type
        events.append(event)
    return events


# --- JSON ---------------------------------------------------------------------------------------------


def test_generate_rag_cot_returns_a_full_record(client, fake) -> None:
    body = payload(rag={"enabled": True, "k": 2, "mode": "lexical"}, cot={"enabled": True})
    response = client.post("/v1/generate", json=body)
    assert response.status_code == 200, response.text
    record = GenerationRecord.model_validate(response.json())

    # RAG + CoT: few-shot stays off; the rag.k retrieved examples go into the system message
    assert not record.config.prompting.few_shot.enabled
    assert record.adjustments == []
    assert [(e.role, e.selector.value, e.rank) for e in record.examples] == [
        ("rag", "lexical", 1), ("rag", "lexical", 2)
    ]
    assert all(e.score is not None and e.diagram_id == "v0_base" for e in record.examples)
    assert record.excluded_item_ids[0] == ITEM and ITEM not in {e.item_id for e in record.examples}

    # examples in the system message (FS + CoT)
    messages = record.rendered_prompt.messages
    assert [m["role"] for m in messages] == ["system", "user"]
    assert "## Example 2" in messages[0]["content"]

    # native thinking on, thinking stripped from the diagram
    config, _ = fake.calls[0]
    assert config.llamacpp.enable_thinking is True and config.llamacpp.max_new_tokens == 2048
    assert record.diagram == DIAGRAM and record.raw_output == ANSWER
    assert [s.type for s in record.trace] == ["thinking"]
    assert record.stop_reason == "stop" and record.best_effort is False
    assert record.token_usage.reasoning_tokens == 8 and record.token_usage.total_tokens == 120
    assert record.generation_info == {"backend": "fake", "served_model": "qwen3.5-9b"}  # no endpoint URL
    assert set(record.template_hashes) == {"chat.jsonl.jinja", "base.jinja", "grammar.gbnf"}
    assert record.timings.total_ms is not None and record.timings.retrieval_ms is not None
    assert record.index_version.startswith("inprocess:")
    assert record.id and record.created_at


def test_generate_plain_few_shot_matches_the_icsa_prompt(client, fake) -> None:
    from prompt_golden_support import PROMPT_CASES

    body = payload(few_shot={"enabled": True, "k": 2}, format="chat", system_prompt=True)
    record = GenerationRecord.model_validate(client.post("/v1/generate", json=body).json())
    icsa = next(c for c in PROMPT_CASES if c.name == "chat__sys-1__gp-0__fs-2")
    rendered = "\n\n".join(f"[{m['role']}]\n{m['content']}" for m in record.rendered_prompt.messages)
    assert rendered == icsa.golden_path.read_text(encoding="utf-8")
    assert [e.selector.value for e in record.examples] == ["random", "random"]
    assert all(e.seed is not None for e in record.examples)
    assert fake.calls[0][0].llamacpp.enable_thinking is False


def test_rag_only_record(client) -> None:
    record = GenerationRecord.model_validate(
        client.post("/v1/generate", json=payload(rag={"enabled": True, "k": 3, "mode": "lexical"})).json()
    )
    assert [e.role for e in record.examples] == ["rag"] * 3
    # RAG alone uses the few-shot layout: one user/assistant turn per retrieved example
    assert [m["role"] for m in record.rendered_prompt.messages] == ["system"] + ["user", "assistant"] * 3 + ["user"]


def test_free_text_paste_of_a_dataset_spec_excludes_it(client) -> None:
    body = payload(few_shot={"enabled": True, "k": 3}, rag={"enabled": True, "k": 3, "mode": "lexical"})
    body.pop("source_item_id")
    body["specification"] = spec() + "\nAlso, the system must log every access."
    record = GenerationRecord.model_validate(client.post("/v1/generate", json=body).json())
    assert record.config.source_item_id is None
    assert ITEM in record.excluded_item_ids and ITEM in record.config.exclude_item_ids
    assert ITEM not in {e.item_id for e in record.examples} and len(record.examples) == 3


def test_free_text_generation_without_dataset_match(client, fake) -> None:
    body = payload(few_shot={"enabled": True, "k": 1})
    body.pop("source_item_id")
    body["specification"] = "A tiny library system: members borrow and return books, librarians manage the catalog."
    record = GenerationRecord.model_validate(client.post("/v1/generate", json=body).json())
    assert record.excluded_item_ids == [] and len(record.examples) == 1
    assert fake.calls[0][1].messages[-1].content == body["specification"]


# --- validation and errors ------------------------------------------------------------------------------


def test_unknown_source_item_is_a_422(client) -> None:
    body = payload()
    body["source_item_id"] = "se2_exams_nope"
    response = client.post("/v1/generate", json=body)
    assert response.status_code == 422 and response.json()["violations"][0]["rule"] == "source_item_known"


def test_cot_with_text_format_is_a_422(client) -> None:
    response = client.post("/v1/generate", json=payload(cot={"enabled": True}, format="text"))
    assert response.status_code == 422 and response.json()["violations"][0]["rule"] == "cot_requires_chat"


def test_inference_failure_is_a_502(client, fake) -> None:
    fake.error = RuntimeError("boom")
    response = client.post("/v1/generate", json=payload())
    assert response.status_code == 502 and response.json()["detail"] == "boom"


def test_missing_client_is_a_503() -> None:
    generation_app.app.dependency_overrides[generation_app.get_engine] = lambda: make_engine(None)
    try:
        response = TestClient(generation_app.app).post("/v1/generate", json=payload())
    finally:
        generation_app.app.dependency_overrides.clear()
    assert response.status_code == 503


# --- SSE ------------------------------------------------------------------------------------------------


def test_sse_stream_events(client) -> None:
    body = payload(few_shot={"enabled": True, "k": 1}, cot={"enabled": True})
    response = client.post("/v1/generate", json=body, headers={"accept": "text/event-stream"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response.text)
    assert [e.type for e in events] == ["status", "status", "status", "status", "thinking", "output", "record"]
    assert [e.data.stage.value for e in events[:4]] == ["resolved", "examples", "prompt", "generating"]
    assert events[2].data.messages[0]["role"] == "system"
    assert events[5].data.kind == "result" and DIAGRAM in events[5].data.content
    assert events[-1].data.record.diagram == DIAGRAM
    # the legacy envelope: {"type": ..., "data": {...}}
    first = json.loads(response.text.split("\n\n")[0].split("data: ", 1)[1])
    assert set(first) == {"type", "data"}


def test_sse_stream_ends_with_error_event(client, fake) -> None:
    fake.error = RuntimeError("boom")
    response = client.post("/v1/generate", json=payload(), headers={"accept": "text/event-stream"})
    events = sse_events(response.text)
    assert events[-1].type == "error" and events[-1].data.message == "boom"
    assert events[-1].data.status_code == 502
    assert "record" not in [e.type for e in events]


def test_error_messages_never_carry_endpoint_urls(client, fake, monkeypatch) -> None:
    monkeypatch.setenv("SEARCH_SERVICE_URL", "http://search-internal:8002")
    fake.error = RuntimeError(
        "HTTPConnectionPool(host='search-internal', port=8002): Max retries exceeded with url: "
        "/v1/search (http://search-internal:8002/v1/search)"
    )
    response = client.post("/v1/generate", json=payload(), headers={"accept": "text/event-stream"})
    message = sse_events(response.text)[-1].data.message
    assert "search-internal" not in message and "http://" not in message
    response = client.post("/v1/generate", json=payload())
    assert response.status_code == 502 and "search-internal" not in response.json()["detail"]


def test_sse_stream_ends_with_one_error_when_the_record_cannot_be_built(client, monkeypatch) -> None:
    def broken(_builder):
        raise OSError("template vanished")

    monkeypatch.setattr("uml_generator.services.generation.engine.template_hashes", broken)
    response = client.post("/v1/generate", json=payload(), headers={"accept": "text/event-stream"})
    types = [e.type for e in sse_events(response.text)]
    assert types[-1] == "error" and types.count("error") == 1 and "record" not in types
    assert client.post("/v1/generate", json=payload()).status_code == 500


def test_sse_constraint_violation_is_still_an_http_422(client) -> None:
    body = payload(gcd=True, cot={"enabled": True})
    response = client.post("/v1/generate", json=body, headers={"accept": "text/event-stream"})
    assert response.status_code == 422


# --- suggest-name -----------------------------------------------------------------------------------------


def test_suggest_name_uses_the_default_model_without_thinking(client, fake) -> None:
    fake.text = 'Title: "Online Auction Platform".'
    response = client.post("/v1/suggest-name", json={"specification": spec()})
    assert response.status_code == 200 and response.json() == {"name": "Online Auction Platform"}
    config, request = fake.calls[0]
    assert config.model == get_catalog().default("generation").model == "qwen3.5-9b"
    assert config.llamacpp.enable_thinking is False
    assert spec()[:50] in request.messages[0].content


def test_suggest_name_unknown_model_is_a_422(client) -> None:
    response = client.post("/v1/suggest-name", json={"specification": "x", "model": {"host": "llamacpp", "model": "nope"}})
    assert response.status_code == 422


def test_suggest_name_failure_is_a_502(client, fake) -> None:
    fake.error = RuntimeError("down")
    assert client.post("/v1/suggest-name", json={"specification": "x"}).status_code == 502


# --- helpers ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("<think>a</think>```plantuml\n[A] -- A_I\n```", "[A] -- A_I"),
        ("```plantuml\n[A]\n```\nfix:\n```plantuml\n[B]\n```", "[B]"),
        ("reasoning without open tag</think>@startuml\n[A]\n@enduml trailing", "@startuml\n[A]\n@enduml"),
    ],
)
def test_extract_diagram(text, expected) -> None:
    assert extract_diagram(text) == expected


def test_clean_name() -> None:
    assert clean_name("<think>hm</think>\n**Hospital Booking System**\nmore", "x") == "Hospital Booking System"
    assert clean_name("", "Design a booking system for hospitals and clinics now") == "Design a booking system for hospitals"
