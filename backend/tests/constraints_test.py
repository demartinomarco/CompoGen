"""Constraint matrix tests for ``domains/constraints.py`` (PLAN §3.5)."""
from __future__ import annotations

import json
from typing import Any

import pytest

from uml_generator.domains.capabilities import ModelCatalog, load_model_catalog, parse_catalog
from uml_generator.domains.constraints import (
    RULES,
    RULES_BY_ID,
    ConstraintViolationError,
    capabilities_response,
    resolve_and_validate,
    split_issues,
    validate_or_raise,
)
from uml_generator.domains.contracts import Adjustment, GenerationRequest, Violation
from uml_generator.domains.contracts.generation import FewShotSelection
from uml_generator.domains.models import ModelHost, PromptFormat

CATALOG_JSON: list[dict[str, Any]] = [
    {  # full-featured llama.cpp chat model
        "location": "local", "model_host": "llamacpp", "group": "qwen", "name": "Qwen3 8B",
        "model": "Qwen3-8B-Q4_K_M", "supports_thinking": True, "supports_tools": True,
        "prompt_formats": ["chat", "text"], "context_size": 32768,
    },
    {  # llama.cpp chat model without thinking/tools, no system prompt
        "location": "local", "model_host": "llamacpp", "group": "gemma", "name": "Gemma",
        "model": "gemma-3-27b-it", "supports_system_prompt": False,
    },
    {  # pre-trained text-only model (prompt_formats defaulted from the -pt suffix)
        "location": "local", "model_host": "llamacpp", "group": "gemma", "name": "Gemma PT",
        "model": "gemma-3-27b-pt",
    },
    {  # API model with thinking and tools
        "location": "remote", "model_host": "openai", "group": "openai", "name": "GPT",
        "model": "gpt-x", "supports_thinking": True, "supports_tools": True,
    },
    {  # llama.cpp model whose GCD is explicitly disabled
        "location": "local", "model_host": "llamacpp", "group": "x", "name": "NoGCD",
        "model": "no-gcd", "supports_gcd": False,
    },
    {  # embedding model
        "location": "local", "model_host": "llamacpp", "group": "qwen", "name": "Qwen3 Embedding 4B",
        "model": "Qwen3-Embedding-4B", "embedding": True, "prompt_formats": [],
        "unknown_future_key": 1,
    },
]

QWEN = ("llamacpp", "Qwen3-8B-Q4_K_M")
GEMMA = ("llamacpp", "gemma-3-27b-it")
GEMMA_PT = ("llamacpp", "gemma-3-27b-pt")
GPT = ("openai", "gpt-x")
NO_GCD = ("llamacpp", "no-gcd")
EMBED = ("llamacpp", "Qwen3-Embedding-4B")


@pytest.fixture(scope="module")
def catalog() -> ModelCatalog:
    return parse_catalog(CATALOG_JSON)


def make_request(model_ref: tuple[str, str] = QWEN, /, **overrides: Any) -> GenerationRequest:
    payload: dict[str, Any] = {
        "specification": "A system with a web shop.",
        "model": {"host": model_ref[0], "model": model_ref[1]},
    }
    payload.update(overrides)
    return GenerationRequest.model_validate(payload)


def violations_of(request: GenerationRequest, catalog: ModelCatalog) -> set[str]:
    _, issues = resolve_and_validate(request, catalog)
    return {i.rule for i in issues if isinstance(i, Violation)}


def adjustments_of(request: GenerationRequest, catalog: ModelCatalog) -> list[Adjustment]:
    _, issues = resolve_and_validate(request, catalog)
    return [i for i in issues if isinstance(i, Adjustment)]


# --- catalog defaults ----------------------------------------------------------------------------


def test_catalog_defaults(catalog: ModelCatalog) -> None:
    gemma = catalog.find("llamacpp", "gemma-3-27b-it")
    assert gemma.prompt_formats == [PromptFormat.CHAT, PromptFormat.TEXT]
    assert gemma.supports_system_prompt is False
    assert gemma.supports_gcd is True
    assert gemma.supports_thinking is False and gemma.supports_tools is False

    pt = catalog.find("llamacpp", "gemma-3-27b-pt")
    assert pt.prompt_formats == [PromptFormat.TEXT]
    assert pt.supports_system_prompt is False

    gpt = catalog.find(ModelHost.OPENAI, "gpt-x")
    assert gpt.prompt_formats == [PromptFormat.CHAT]
    assert gpt.supports_gcd is False

    assert catalog.find("llamacpp", "Qwen3-Embedding-4B").embedding is True
    assert [m.model for m in catalog.embedding_models()] == ["Qwen3-Embedding-4B"]
    assert catalog.find("gemini", "Qwen3-8B-Q4_K_M") is None


def test_real_catalog_loads() -> None:
    catalog = load_model_catalog()
    assert catalog.models
    assert catalog.generation_models() and catalog.embedding_models()
    for model in catalog.generation_models():
        assert model.prompt_formats
    for model in catalog.embedding_models():
        assert model.prompt_formats == []


def test_catalog_rejects_bad_entries(tmp_path) -> None:
    path = tmp_path / "models.json"
    path.write_text(json.dumps([{"location": "moon", "model_host": "llamacpp", "group": "g",
                                 "name": "n", "model": "m"}]))
    with pytest.raises(ValueError):
        load_model_catalog(path)
    with pytest.raises(ValueError):
        parse_catalog({"not": "a list"})


# --- defaults ---------------------------------------------------------------------------------------


def test_plain_request_is_valid_and_resolved(catalog: ModelCatalog) -> None:
    resolved, issues = resolve_and_validate(make_request(source_item_id="se2_exams_x"), catalog)
    assert issues == []
    assert resolved.model.location.value == "local"
    assert resolved.prompting.format == PromptFormat.CHAT
    assert resolved.prompting.system_prompt is True
    assert resolved.prompting.few_shot.selection == FewShotSelection.RANDOM
    assert resolved.exclude_item_ids == ["se2_exams_x"]


def test_resolution_does_not_mutate_input(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"rag": {"enabled": True}, "cot": {"enabled": True}})
    before = request.model_dump()
    resolve_and_validate(request, catalog)
    assert request.model_dump() == before


def test_text_only_model_defaults_to_text_without_system_prompt(catalog: ModelCatalog) -> None:
    resolved, issues = resolve_and_validate(make_request(GEMMA_PT), catalog)
    assert issues == []
    assert resolved.prompting.format == PromptFormat.TEXT
    assert resolved.prompting.system_prompt is False


def test_model_without_system_prompt_defaults_false(catalog: ModelCatalog) -> None:
    resolved, issues = resolve_and_validate(make_request(GEMMA), catalog)
    assert issues == []
    assert resolved.prompting.system_prompt is False


def test_text_format_resolves_no_system_prompt(catalog: ModelCatalog) -> None:
    resolved, issues = resolve_and_validate(make_request(prompting={"format": "text"}), catalog)
    assert issues == []
    assert resolved.prompting.system_prompt is False


def test_exclude_ids_keep_client_values_and_dedupe(catalog: ModelCatalog) -> None:
    request = make_request(source_item_id="a", exclude_item_ids=["b", "a", "b"])
    resolved, _ = resolve_and_validate(request, catalog)
    assert resolved.exclude_item_ids == ["b", "a"]


# --- violations ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "overrides", "rules"),
    [
        (("llamacpp", "missing"), {}, {"model_known"}),
        (("gemini", "Qwen3-8B-Q4_K_M"), {}, {"model_known"}),
        (QWEN, {"model": {"host": "llamacpp", "model": QWEN[1], "location": "remote"}}, {"model_known"}),
        (EMBED, {}, {"model_can_generate"}),
        (GPT, {"prompting": {"format": "text"}}, {"prompt_format_supported"}),
        (GEMMA_PT, {"prompting": {"format": "chat"}}, {"prompt_format_supported"}),
        (GEMMA_PT, {"prompting": {"system_prompt": True}}, {"text_only_model"}),
        (GEMMA_PT, {"prompting": {"cot": {"enabled": True}}}, {"text_only_model"}),
        (GEMMA_PT, {"agentic": {"enabled": True}}, {"text_only_model"}),
        (GEMMA, {"prompting": {"system_prompt": True}}, {"system_prompt_supported"}),
        (QWEN, {"prompting": {"format": "text", "system_prompt": True}}, {"system_prompt_supported"}),
        (GEMMA, {"prompting": {"cot": {"enabled": True}}}, {"cot_requires_thinking"}),
        (QWEN, {"prompting": {"format": "text", "cot": {"enabled": True}}}, {"cot_requires_chat"}),
        (GEMMA, {"agentic": {"enabled": True}}, {"agentic_requires_tools"}),
        (QWEN, {"prompting": {"format": "text"}, "agentic": {"enabled": True}}, {"agentic_requires_chat"}),
        (GPT, {"prompting": {"gcd": True}}, {"gcd_requires_llamacpp"}),
        (NO_GCD, {"prompting": {"gcd": True}}, {"gcd_requires_llamacpp"}),
        (QWEN, {"prompting": {"gcd": True, "cot": {"enabled": True}}}, {"gcd_not_with_cot"}),
        (QWEN, {"prompting": {"gcd": True}, "agentic": {"enabled": True}}, {"gcd_not_with_agentic"}),
        (QWEN, {"agentic": {"enabled": True, "tools": ["all_checks"]}}, {"agentic_tools_known"}),
        (GPT, {"prompting": {"gcd": True, "cot": {"enabled": True}}}, {"gcd_requires_llamacpp", "gcd_not_with_cot"}),
        (QWEN, {"decoding": {"max_tokens": 40000}}, {"max_tokens_within_context"}),
        (GEMMA_PT, {"agentic": {"enabled": True, "thinking": True}}, {"text_only_model", "agentic_thinking_requires_thinking"}),
    ],
)
def test_violations(catalog: ModelCatalog, model, overrides, rules) -> None:
    request = make_request(model, **overrides)
    assert violations_of(request, catalog) == rules
    with pytest.raises(ConstraintViolationError) as info:
        validate_or_raise(request, catalog)
    assert {v.rule for v in info.value.violations} == rules
    body = info.value.to_response().model_dump(mode="json")
    assert {v["rule"] for v in body["violations"]} == rules


@pytest.mark.parametrize(
    ("model", "overrides"),
    [
        (QWEN, {"prompting": {"gcd": True, "grammar_prompting": True}}),
        (QWEN, {"prompting": {"cot": {"enabled": True}}}),
        (QWEN, {"agentic": {"enabled": True, "tools": ["evaluate_diagram"], "metrics": ["syntax"]}}),
        (QWEN, {"prompting": {"cot": {"enabled": True}}, "agentic": {"enabled": True}}),
        (QWEN, {"decoding": {"max_tokens": 32768, "temperature": 0.0, "top_k": 1, "seed": 7}}),
        (GPT, {"prompting": {"cot": {"enabled": True}, "grammar_prompting": True}}),
        (GPT, {"agentic": {"enabled": True}}),
        (GEMMA_PT, {"prompting": {"gcd": True, "few_shot": {"enabled": True, "k": 3}}}),
        (GEMMA, {"prompting": {"rag": {"enabled": True, "mode": "semantic", "k": 5}}}),
    ],
)
def test_valid_combinations(catalog: ModelCatalog, model, overrides) -> None:
    assert violations_of(make_request(model, **overrides), catalog) == set()


# --- coercions ----------------------------------------------------------------------------------


def test_rag_cot_forces_few_shot(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"rag": {"enabled": True, "k": 5, "mode": "semantic"},
                                      "cot": {"enabled": True}})
    resolved, adjustments = validate_or_raise(request, catalog)
    assert resolved.prompting.few_shot.enabled is True
    assert resolved.prompting.few_shot.k == 3  # min(rag.k, 3)
    assert resolved.prompting.few_shot.selection == FewShotSelection.SEMANTIC
    assert {(a.rule, a.field) for a in adjustments} == {
        ("rag_cot_forces_few_shot", "prompting.few_shot.enabled"),
        ("rag_cot_forces_few_shot", "prompting.few_shot.k"),
    }


def test_rag_cot_keeps_user_k(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"rag": {"enabled": True, "k": 1},
                                      "few_shot": {"k": 2}, "cot": {"enabled": True}})
    resolved, adjustments = validate_or_raise(request, catalog)
    assert resolved.prompting.few_shot.enabled and resolved.prompting.few_shot.k == 2
    assert [a.field for a in adjustments] == ["prompting.few_shot.enabled"]


def test_rag_cot_with_few_shot_already_on_is_unchanged(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"rag": {"enabled": True}, "few_shot": {"enabled": True, "k": 1},
                                      "cot": {"enabled": True}})
    assert adjustments_of(request, catalog) == []


def test_rag_without_cot_does_not_force_few_shot(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"rag": {"enabled": True}})
    resolved, adjustments = validate_or_raise(request, catalog)
    assert resolved.prompting.few_shot.enabled is False
    assert adjustments == []


@pytest.mark.parametrize(
    ("rag", "given", "expected", "adjusted"),
    [
        ({"enabled": False}, None, "random", False),
        ({"enabled": False}, "random", "random", False),
        ({"enabled": False}, "semantic", "random", True),
        ({"enabled": True, "mode": "lexical"}, None, "lexical", False),
        ({"enabled": True, "mode": "lexical"}, "random", "lexical", True),
        ({"enabled": True, "mode": "semantic"}, "lexical", "semantic", True),
        ({"enabled": True, "mode": "semantic"}, "semantic", "semantic", False),
    ],
)
def test_few_shot_selection_follows_rag(catalog: ModelCatalog, rag, given, expected, adjusted) -> None:
    few_shot: dict[str, Any] = {"enabled": True, "k": 2}
    if given is not None:
        few_shot["selection"] = given
    resolved, adjustments = validate_or_raise(make_request(prompting={"rag": rag, "few_shot": few_shot}), catalog)
    assert resolved.prompting.few_shot.selection.value == expected
    assert [a.rule for a in adjustments] == (["few_shot_selection_follows_rag"] if adjusted else [])


def test_selection_normalised_silently_when_few_shot_off(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"few_shot": {"selection": "semantic"}})
    resolved, adjustments = validate_or_raise(request, catalog)
    assert resolved.prompting.few_shot.selection == FewShotSelection.RANDOM
    assert adjustments == []


def test_few_shot_k_zero_is_turned_off(catalog: ModelCatalog) -> None:
    resolved, adjustments = validate_or_raise(make_request(prompting={"few_shot": {"enabled": True}}), catalog)
    assert resolved.prompting.few_shot.enabled is False
    assert [a.rule for a in adjustments] == ["few_shot_k_zero"]


def test_violations_and_adjustments_are_reported_together(catalog: ModelCatalog) -> None:
    request = make_request(GEMMA, prompting={"rag": {"enabled": True}, "cot": {"enabled": True}})
    _, issues = resolve_and_validate(request, catalog)
    adjustments, violations = split_issues(issues)
    assert [v.rule for v in violations] == ["cot_requires_thinking"]
    assert adjustments and all(a.rule == "rag_cot_forces_few_shot" for a in adjustments)


def test_capabilities_of_single_model(catalog: ModelCatalog) -> None:
    qwen = catalog.find(*QWEN)
    assert violations_of(make_request(prompting={"cot": {"enabled": True}}), qwen) == set()
    assert violations_of(make_request(GPT), qwen) == {"model_known"}


# --- schema ranges ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"prompting": {"few_shot": {"k": 4}}},
        {"prompting": {"few_shot": {"k": -1}}},
        {"prompting": {"rag": {"k": 0}}},
        {"prompting": {"rag": {"k": 6}}},
        {"agentic": {"max_iterations": 0}},
        {"agentic": {"metrics": ["bleu"]}},
        {"prompting": {"few_shot": {"selection": "structural"}}},
    ],
)
def test_schema_ranges(overrides) -> None:
    with pytest.raises(ValueError):
        make_request(**overrides)


# --- rule catalogue -------------------------------------------------------------------------------


def test_rules_are_unique_and_cover_every_emitted_rule(catalog: ModelCatalog) -> None:
    assert len(RULES_BY_ID) == len(RULES)
    emitted = {
        "model_known", "model_can_generate", "prompt_format_supported", "text_only_model",
        "system_prompt_supported", "cot_requires_thinking", "cot_requires_chat", "agentic_requires_tools", "agentic_requires_chat", "agentic_tools_known",
        "agentic_thinking_requires_thinking", "agentic_excludes_prompting",
        "gcd_requires_llamacpp", "gcd_not_with_cot", "gcd_not_with_agentic", "max_tokens_within_context",
        "rag_cot_forces_few_shot", "few_shot_k_zero", "few_shot_selection_follows_rag",
        "source_item_known",  # emitted by the generation service (needs the dataset store)
    }
    assert emitted <= set(RULES_BY_ID)


def test_capabilities_response_is_serializable(catalog: ModelCatalog) -> None:
    body = json.loads(capabilities_response(catalog).model_dump_json())
    assert {m["model"] for m in body["models"]} >= {"Qwen3-8B-Q4_K_M", "gemma-3-27b-pt"}
    assert {r["kind"] for r in body["rules"]} == {"violation", "coercion", "schema"}
    assert body["limits"]["few_shot_k_max"] == 3
    assert len(body["search_modes"]) == 4


# --- agentic mode (G4+G5) -----------------------------------------------------------------------


def test_agentic_turns_few_shot_rag_and_cot_off(catalog: ModelCatalog) -> None:
    request = make_request(
        prompting={"few_shot": {"enabled": True, "k": 2}, "rag": {"enabled": True, "k": 3},
                   "cot": {"enabled": True}},
        agentic={"enabled": True},
    )
    resolved, adjustments = validate_or_raise(request, catalog)
    p = resolved.prompting
    assert (p.few_shot.enabled, p.rag.enabled, p.cot.enabled) == (False, False, False)
    # RAG + CoT must not force few-shot back on once agentic mode has turned them off.
    assert {(a.rule, a.field) for a in adjustments} == {
        ("agentic_excludes_prompting", "prompting.few_shot.enabled"),
        ("agentic_excludes_prompting", "prompting.rag.enabled"),
        ("agentic_excludes_prompting", "prompting.cot.enabled"),
    }


def test_agentic_without_prompting_reports_nothing(catalog: ModelCatalog) -> None:
    request = make_request(prompting={"few_shot": {"enabled": False}}, agentic={"enabled": True})
    _, adjustments = validate_or_raise(request, catalog)
    assert [a for a in adjustments if a.rule == "agentic_excludes_prompting"] == []


def test_agentic_cot_on_model_without_thinking_is_coerced_not_rejected(catalog: ModelCatalog) -> None:
    # CoT is turned off by the agentic coercion before the CoT checks run, so the only
    # violation left is the model's lack of tools.
    request = make_request(GEMMA, prompting={"cot": {"enabled": True}}, agentic={"enabled": True})
    assert violations_of(request, catalog) == {"agentic_requires_tools"}


@pytest.mark.parametrize(("model", "expected"), [(QWEN, True), (GPT, True)])
def test_agentic_thinking_follows_the_model(catalog: ModelCatalog, model, expected) -> None:
    resolved, _ = validate_or_raise(make_request(model, agentic={"enabled": True}), catalog)
    assert resolved.agentic.thinking is expected


def test_agentic_thinking_can_be_switched_off(catalog: ModelCatalog) -> None:
    resolved, _ = validate_or_raise(make_request(agentic={"enabled": True, "thinking": False}), catalog)
    assert resolved.agentic.thinking is False


def test_agentic_thinking_is_not_resolved_without_agentic(catalog: ModelCatalog) -> None:
    resolved, _ = validate_or_raise(make_request(), catalog)
    assert resolved.agentic.thinking is None


def test_capabilities_rules_include_agentic_rules(catalog: ModelCatalog) -> None:
    body = json.loads(capabilities_response(catalog).model_dump_json())
    kinds = {r["id"]: r["kind"] for r in body["rules"]}
    assert kinds["agentic_excludes_prompting"] == "coercion"
    assert kinds["agentic_thinking_requires_thinking"] == "violation"


# --- G12: default output cap ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, 4096),
        ({"prompting": {"cot": {"enabled": True}}}, 16384),
        ({"agentic": {"enabled": True}}, 16384),  # QWEN thinks between tool calls
        ({"agentic": {"enabled": True, "thinking": False}}, 4096),
        ({"decoding": {"max_tokens": 1000}}, 1000),  # explicit values are kept
    ],
)
def test_default_max_tokens(catalog: ModelCatalog, overrides, expected) -> None:
    resolved, adjustments = validate_or_raise(make_request(**overrides), catalog)
    assert resolved.decoding.max_tokens == expected
    assert not [a for a in adjustments if a.field == "decoding.max_tokens"]  # silent default


def test_default_max_tokens_is_capped_by_the_context_and_llamacpp_only(catalog: ModelCatalog) -> None:
    from uml_generator.domains.constraints import default_max_tokens

    assert default_max_tokens(thinking=True, context_size=8192) == 8192
    assert default_max_tokens(thinking=False, context_size=None) == 4096
    resolved, _ = validate_or_raise(make_request(GPT), catalog)
    assert resolved.decoding.max_tokens is None
