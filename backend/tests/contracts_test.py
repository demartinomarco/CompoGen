"""Round-trip and validation tests for the shared contracts and the ModelConfig mapping."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

import pytest
from pydantic import TypeAdapter, ValidationError

from uml_generator.domains.config_mapping import (
    dataset_item_key,
    few_shot_k,
    to_model_config,
    unsupported_features,
)
from uml_generator.domains.contracts import (
    DEFAULT_HEURISTICS,
    METRICS,
    EvaluationReport,
    EvaluationRequest,
    FeedbackCreate,
    GenerationRecord,
    GenerationRequest,
    MetricFamily,
    MetricId,
    MetricMode,
    MetricResult,
    QueryType,
    SearchHit,
    SearchMode,
    SearchPage,
    SearchRequest,
    SearchTarget,
    default_suite,
    search_path,
)
from uml_generator.domains.models import (
    AgenticMode,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)


def full_request() -> GenerationRequest:
    return GenerationRequest.model_validate({
        "specification": "A web shop with payments.",
        "source_item_id": "se2_exams_20200904",
        "model": {"host": "llamacpp", "model": "Qwen3-8B-Q4_K_M", "location": "local"},
        "prompting": {
            "few_shot": {"enabled": True, "k": 2, "selection": "random", "datasets": ["se2_exams"]},
            "rag": {"enabled": False, "k": 3, "mode": "semantic", "datasets": None, "target": "diagram"},
            "cot": {"enabled": True},
            "grammar_prompting": True,
            "gcd": False,
            "format": "chat",
            "system_prompt": True,
        },
        "agentic": {"enabled": True, "max_iterations": 6, "tools": ["all_checks"], "metrics": ["syntax"]},
        "decoding": {"temperature": 0.3, "top_k": 1, "max_tokens": 4096, "seed": 21},
        "exclude_item_ids": ["se2_exams_20200904"],
    })


# --- generation ---------------------------------------------------------------------------------


def test_generation_request_round_trip() -> None:
    request = full_request()
    again = GenerationRequest.model_validate_json(request.model_dump_json())
    assert again == request


def test_generation_request_minimal_defaults() -> None:
    request = GenerationRequest.model_validate(
        {"specification": "x", "model": {"host": "openai", "model": "gpt"}}
    )
    p = request.prompting
    assert not p.few_shot.enabled and not p.rag.enabled and not p.cot.enabled and not p.gcd
    assert p.format is None and p.system_prompt is None
    assert request.agentic.enabled is False
    assert request.decoding.seed == 0
    assert request.exclude_item_ids == []


@pytest.mark.parametrize(
    "payload",
    [
        {"specification": "", "model": {"host": "openai", "model": "gpt"}},
        {"specification": "x", "model": {"host": "nope", "model": "gpt"}},
        {"specification": "x", "model": {"host": "openai", "model": "gpt"}, "unknown": 1},
        {"specification": "x", "model": {"host": "openai", "model": "gpt"}, "prompting": {"cot": True}},
        {"specification": "x", "model": {"host": "openai", "model": "gpt"},
         "decoding": {"temperature": 3.0}},
    ],
)
def test_generation_request_rejects_invalid(payload) -> None:
    with pytest.raises(ValidationError):
        GenerationRequest.model_validate(payload)


def test_generation_record_round_trip_with_trace() -> None:
    now = datetime(2026, 11, 26, tzinfo=timezone.utc)
    record = GenerationRecord.model_validate({
        "id": "g1",
        "created_at": now,
        "config": full_request().model_dump(),
        "adjustments": [{"rule": "few_shot_k_zero", "field": "prompting.few_shot.enabled",
                         "old": True, "new": False, "message": "off"}],
        "rendered_prompt": {"format": "chat", "messages": [{"role": "user", "content": "hi"}]},
        "examples": [{"item_id": "lissa_teammates", "diagram_id": "v0_base", "score": 0.7,
                      "selector": "semantic", "role": "rag", "rank": 1}],
        "excluded_item_ids": ["se2_exams_20200904"],
        "trace": [
            {"type": "thinking", "content": "Let me think"},
            {"type": "tool_call", "id": "c1", "name": "syntax_check", "arguments": {"diagram": "@startuml"}},
            {"type": "tool_result", "call_id": "c1", "name": "syntax_check", "result": {"valid": True}},
            {"type": "output", "content": "@startuml\n@enduml"},
        ],
        "diagram": "@startuml\n@enduml",
        "raw_output": "<think>…</think>@startuml\n@enduml",
        "generation_info": {"endpoint": "llama-swap", "model": "Qwen3-8B-Q4_K_M"},
        "timings": {"started_at": now, "finished_at": now, "total_ms": 1200},
        "token_usage": {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30, "reasoning_tokens": 5},
        "code_version": "abc123",
        "template_hashes": {"chat.jsonl.jinja": "deadbeef"},
        "index_version": "specs-v1",
    })
    assert [type(step).__name__ for step in record.trace] == [
        "ThinkingStep", "ToolCallStep", "ToolResultStep", "OutputStep"
    ]
    assert GenerationRecord.model_validate_json(record.model_dump_json()) == record


def test_trace_rejects_unknown_step_type() -> None:
    with pytest.raises(ValidationError):
        GenerationRecord.model_validate({
            "config": full_request().model_dump(), "trace": [{"type": "nope", "content": "x"}]
        })


# --- ModelConfig mapping ----------------------------------------------------------------------------


def test_to_model_config_llamacpp() -> None:
    config = to_model_config(full_request(), embedding_model="Qwen3-Embedding-4B", context_size=32768)
    assert isinstance(config, ModelConfig)
    assert config.task_type == TaskType.GENERATION
    assert config.prompt_format == PromptFormat.CHAT
    assert config.model_host == ModelHost.LLAMACPP
    assert config.model == "Qwen3-8B-Q4_K_M"
    assert config.few_shot_k == 2
    assert config.grammar_prompting is True
    # the contract item id is mapped to the dataset-store key the executors look up
    assert config.dataset_item == "se2_exams/20200904"
    assert config.seed == 21
    assert config.supports_system_prompt is True
    assert config.agentic.mode == AgenticMode.MODEL_TOOLS
    assert config.agentic.max_tool_iterations == 6
    assert config.agentic.enabled_tools == ("all_checks",)
    assert config.agentic.embedding_model == "Qwen3-Embedding-4B"
    ll = config.llamacpp
    assert ll.enable_thinking is True and ll.preserve_thinking is True
    assert ll.grammar_constrained_generation is False
    assert ll.temperature == 0.3 and ll.top_k == 1 and ll.max_new_tokens == 4096 and ll.n_ctx == 32768
    assert ll.model_path is None  # remote only: no local weights
    assert config.openai is None and config.gemini is None and config.mistral is None
    # the result must validate as the existing API payload does
    assert TypeAdapter(ModelConfig).validate_python(asdict(config)) == config


@pytest.mark.parametrize(
    ("host", "field"),
    [("openai", "openai"), ("gemini", "gemini"), ("mistral", "mistral")],
)
def test_to_model_config_api_hosts(host, field) -> None:
    request = GenerationRequest.model_validate({
        "specification": "x", "source_item_id": "lissa_bbb", "model": {"host": host, "model": "m"},
        "decoding": {"temperature": 0.5},
    })
    config = to_model_config(request)
    assert getattr(config, field).temperature == 0.5
    assert config.llamacpp is None and config.agentic is None
    assert config.few_shot_k == 0


def test_few_shot_k_is_zero_when_disabled() -> None:
    request = full_request().model_copy(deep=True)
    request.prompting.few_shot.enabled = False
    assert few_shot_k(request) == 0
    assert to_model_config(request).few_shot_k == 0


def test_unsupported_features() -> None:
    assert unsupported_features(full_request()) == ["few_shot_datasets"]
    request = GenerationRequest.model_validate({
        "specification": "x", "model": {"host": "openai", "model": "m"},
        "prompting": {"rag": {"enabled": True}, "few_shot": {"enabled": True, "k": 1, "selection": "lexical"}},
        "exclude_item_ids": ["other"],
    })
    assert unsupported_features(request) == [
        "free_text_specification", "rag", "similarity_few_shot_selection", "exclude_item_ids"
    ]
    assert to_model_config(request).dataset_item == ""


def test_dataset_item_key() -> None:
    from uml_generator.storage.dataset_store import get_dataset_item

    assert dataset_item_key("se2_exams_20200904") == "se2_exams/20200904"
    assert dataset_item_key("se2_exams/20200904") == "se2_exams/20200904"
    assert get_dataset_item(dataset_item_key("lissa_teammates")).make_item_id() == "lissa_teammates"
    assert dataset_item_key(None) == ""
    with pytest.raises(ValueError):
        dataset_item_key("se2_exams_nope")


# --- evaluation ---------------------------------------------------------------------------------


def test_metric_registry() -> None:
    assert len(METRICS) == 8 and set(METRICS) == set(MetricId)
    assert [m.number for m in METRICS.values()] == list(range(1, 9))
    by_family = {f: {m.id for m in METRICS.values() if m.family == f} for f in MetricFamily}
    assert by_family[MetricFamily.SYNTACTIC] == {MetricId.SYNTAX, MetricId.CODEBLEU}
    assert by_family[MetricFamily.STRUCTURAL] == {MetricId.GRAPH_SIMILARITY, MetricId.HEURISTICS}
    for info in METRICS.values():
        assert info.needs_reference == (info.mode == MetricMode.EXTRINSIC)
    assert {m.id for m in METRICS.values() if m.needs_judge} == {
        MetricId.LLM_JUDGE_SPEC, MetricId.LLM_JUDGE_REFERENCE
    }
    assert {m.id for m in METRICS.values() if m.needs_embedding} == {
        MetricId.EMBEDDING_SPEC, MetricId.EMBEDDING_REFERENCE, MetricId.GRAPH_SIMILARITY
    }


def test_default_heuristics_and_suite() -> None:
    assert len(DEFAULT_HEURISTICS) == 11 and len(set(DEFAULT_HEURISTICS)) == 11
    assert not any(METRICS[m].needs_reference for m in default_suite(has_reference=False))
    assert MetricId.CODEBLEU not in default_suite(has_reference=True)
    assert MetricId.GRAPH_SIMILARITY in default_suite(has_reference=True)


def test_evaluation_request_reference_one_of() -> None:
    EvaluationRequest.model_validate({"candidate": "@startuml", "reference": {"item_id": "a", "diagram_id": "v0_base"}})
    EvaluationRequest.model_validate({"candidate": "@startuml", "reference": {"text": "@startuml"}})
    for bad in ({}, {"item_id": "a", "text": "b"}, {"text": "b", "diagram_id": "v0_base"}):
        with pytest.raises(ValidationError):
            EvaluationRequest.model_validate({"candidate": "@startuml", "reference": bad})
    with pytest.raises(ValidationError):
        EvaluationRequest.model_validate({"candidate": "@startuml", "metrics": ["bleu"]})


def test_evaluation_report_round_trip() -> None:
    report = EvaluationReport(
        request=EvaluationRequest(candidate="@startuml", specification="spec", heuristics="all"),
        results=[
            MetricResult(metric=MetricId.EMBEDDING_SPEC, family=MetricFamily.SEMANTIC,
                         mode=MetricMode.INTRINSIC, raw_value=0.61, threshold=0.55, decision=True, pi=0.8,
                         calibration_id="embedding/intrinsic/Qwen3-Embedding-4B",
                         calibration_backend="st-hf", provisional=True, model="Qwen3-Embedding-4B"),
            MetricResult(metric=MetricId.HEURISTICS, family=MetricFamily.STRUCTURAL,
                         mode=MetricMode.INTRINSIC,
                         heuristics=[{"name": "density", "value": 0.2, "direction": "neutral"}]),
            MetricResult(metric=MetricId.CODEBLEU, family=MetricFamily.SYNTACTIC,
                         mode=MetricMode.EXTRINSIC, status="skipped"),
        ],
    )
    assert EvaluationReport.model_validate_json(report.model_dump_json()) == report
    assert report.model_dump(mode="json")["results"][0]["calibration_backend"] == "st-hf"


# --- search -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("target", "query_type", "default", "allowed", "denied"),
    [
        ("specifications", "text", "lexical", ["lexical", "semantic"], ["structural"]),
        ("specifications", "diagram", "semantic", ["semantic"], ["lexical", "structural"]),
        ("diagrams", "diagram", "semantic", ["semantic", "structural"], ["lexical"]),
        ("diagrams", "text", "semantic", ["semantic"], ["lexical", "structural"]),
    ],
)
def test_search_modes(target, query_type, default, allowed, denied) -> None:
    base = {"target": target, "query_type": query_type, "query": "q"}
    assert SearchRequest.model_validate(base).mode == SearchMode(default)
    for mode in allowed:
        assert SearchRequest.model_validate({**base, "mode": mode}).mode == SearchMode(mode)
    for mode in denied:
        with pytest.raises(ValidationError):
            SearchRequest.model_validate({**base, "mode": mode})


def test_search_request_defaults_and_paths() -> None:
    request = SearchRequest(target=SearchTarget.DIAGRAMS, query_type=QueryType.DIAGRAM, query="@startuml")
    assert request.page == 1 and request.page_size == 10 and request.datasets is None
    assert search_path(SearchTarget.SPECIFICATIONS, QueryType.TEXT) == "/v1/search/specifications/from-text"
    with pytest.raises(ValidationError):
        SearchRequest(target="diagrams", query_type="text", query="q", page=0)


def test_search_page_round_trip() -> None:
    page = SearchPage(
        target="diagrams", query_type="diagram", mode="structural", total=1, page=1, page_size=10,
        hits=[SearchHit(id="se2_exams_x/v0_base", item_id="se2_exams_x", dataset="se2_exams", kind="diagram",
                        title="X", score=0.9, snippet="[A] -- B_I", alternatives=["v0_base", "v1_base"])],
    )
    assert SearchPage.model_validate_json(page.model_dump_json()) == page


# --- feedback -------------------------------------------------------------------------------------


def test_feedback_create() -> None:
    fb = FeedbackCreate.model_validate({"target_type": "generation", "target_id": "g1", "rating": "up"})
    assert fb.comment is None
    with pytest.raises(ValidationError):
        FeedbackCreate.model_validate({"target_type": "nonsense", "target_id": "g1", "rating": "up"})
    with pytest.raises(ValidationError):
        FeedbackCreate.model_validate({"target_type": "generation", "target_id": "g1", "rating": 5})


@pytest.mark.parametrize(("thinking", "expected"), [(True, True), (False, False), (None, False)])
def test_to_model_config_agentic_thinking(thinking, expected) -> None:
    """Agentic mode (CoT always off) switches native thinking on through ``agentic.thinking``."""
    request = GenerationRequest.model_validate({
        "specification": "x", "model": {"host": "llamacpp", "model": "Qwen3-8B-Q4_K_M"},
        "agentic": {"enabled": True, "thinking": thinking},
    })
    ll = to_model_config(request).llamacpp
    assert ll.enable_thinking is expected and ll.preserve_thinking is expected
    assert ll.parse_tool_calls is True


def test_to_model_config_agentic_thinking_ignored_without_agentic() -> None:
    request = GenerationRequest.model_validate({
        "specification": "x", "model": {"host": "llamacpp", "model": "Qwen3-8B-Q4_K_M"},
        "agentic": {"enabled": False, "thinking": True},
    })
    assert to_model_config(request).llamacpp.enable_thinking is False
