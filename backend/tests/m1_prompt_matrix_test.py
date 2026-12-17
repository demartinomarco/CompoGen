"""M1 prompt matrix (PLAN §3.4): golden files per mode and layout invariants."""
from __future__ import annotations

from dataclasses import replace

import pytest

from m1_prompt_support import (
    FEW_SHOT_K,
    M1_CASES,
    MATRIX,
    RAG_K,
    SOURCE_ITEM_ID,
    M1Case,
    make_executor,
    prepare,
    render,
)
from prompt_golden_support import PROMPT_CASES, PromptCase
from uml_generator.domains.models import AgenticConfig, AgenticMode, PromptFormat, PromptingOptions
from uml_generator.inference.generation_executor import GenerationExecutor
from uml_generator.prompts.few_shot import ExampleReference, FewShotSelector

ROWS = {row.name: row for row in MATRIX}
REFERENCE_INTRO = "These are reference systems similar to the one you will design."
EXAMPLES_INTRO = "The following are examples of *informal specifications*"
COT_REMINDER = "At the end of your reasoning, state explicitly the final diagram"


def case(row: str, prompt_format: PromptFormat = PromptFormat.CHAT, system: bool = True) -> M1Case:
    return M1Case(ROWS[row], prompt_format, system)


def roles(prepared) -> list[str]:
    return [message.role for message in prepared.request.messages]


def test_goldens_cover_the_matrix() -> None:
    assert len(M1_CASES) == 17  # + rag_cot (chat, with and without a system prompt)
    assert [c.name for c in M1_CASES if not c.golden_path.is_file()] == []


@pytest.mark.parametrize("m1_case", M1_CASES, ids=lambda c: c.name)
def test_prompt_matches_m1_golden(m1_case: M1Case) -> None:
    assert render(m1_case) == m1_case.golden_path.read_text(encoding="utf-8")


@pytest.mark.parametrize("icsa_case", PROMPT_CASES, ids=lambda c: c.name)
def test_options_with_everything_off_reproduce_the_icsa_prompt(icsa_case: PromptCase) -> None:
    # PromptingOptions present (service path) but CoT / RAG off and only the source item excluded.
    options = PromptingOptions(source_item_id=SOURCE_ITEM_ID, exclude_item_ids=(SOURCE_ITEM_ID,))
    request = make_executor(icsa_case.prompt_format).prepare_prompt(icsa_case.config(), options).request
    assert GenerationExecutor._serialize_request(request) == icsa_case.golden_path.read_text(encoding="utf-8")


def test_few_shot_row_is_the_icsa_layout() -> None:
    prepared = prepare(case("fs"))
    assert roles(prepared) == ["system", "user", "assistant", "user", "assistant", "user"]
    assert [e.selector for e in prepared.few_shot_examples] == ["random", "random"]
    assert all(e.seed is not None and e.diagram_id.endswith("_base") for e in prepared.few_shot_examples)


def test_cot_only_adds_the_final_diagram_reminder() -> None:
    prepared = prepare(case("cot"))
    assert roles(prepared) == ["system", "user"]
    assert COT_REMINDER in prepared.request.messages[0].content
    no_cot = prepare(case("cot"), cot=False)
    assert prepared.request.messages[0].content.replace(" " + _reminder(), "") == no_cot.request.messages[0].content
    assert prepared.request.messages[1] == no_cot.request.messages[1]


def _reminder() -> str:
    return "At the end of your reasoning, state explicitly the final diagram within a PlantUML markdown codeblock."


@pytest.mark.parametrize("system", [True, False])
def test_rag_puts_the_retrieved_examples_in_user_assistant_turns(system: bool) -> None:
    """RAG alone uses the few-shot layout: one user/assistant turn per retrieved example."""
    prepared = prepare(case("rag", system=system))
    assert roles(prepared) == (["system"] if system else []) + ["user", "assistant"] * RAG_K + ["user"]
    assert REFERENCE_INTRO not in prepared.request.messages[-1].content
    assert len(prepared.rag_examples) == RAG_K and prepared.few_shot_examples == []
    assert all(e.selector == "lexical" and e.score is not None for e in prepared.rag_examples)
    assert SOURCE_ITEM_ID not in {e.item_id for e in prepared.rag_examples}


@pytest.mark.parametrize(("prompt_format", "system"), [(PromptFormat.CHAT, True), (PromptFormat.CHAT, False),
                                                       (PromptFormat.TEXT, False)])
def test_rag_renders_like_few_shot_rag_with_the_same_k(prompt_format, system) -> None:
    assert RAG_K == FEW_SHOT_K
    rag = prepare(case("rag", prompt_format, system)).request
    fs_rag = prepare(case("fs_rag", prompt_format, system)).request
    assert (rag.messages, rag.prompt_text) == (fs_rag.messages, fs_rag.prompt_text)


def test_rag_text_prompt_has_the_examples_as_blocks_before_the_target() -> None:
    prompt = prepare(case("rag", PromptFormat.TEXT, False)).request.prompt_text
    assert REFERENCE_INTRO not in prompt
    assert prompt.index("## System ID 1") < prompt.index(f"## System ID {RAG_K + 1}")
    assert prompt.endswith("```plantuml")


@pytest.mark.parametrize("system", [True, False])
def test_few_shot_cot_moves_random_examples_to_the_system_message(system: bool) -> None:
    prepared = prepare(case("fs_cot", system=system))
    assert prepared.examples_in_system
    assert roles(prepared) == (["system", "user"] if system else ["user"])
    first = prepared.request.messages[0].content
    assert EXAMPLES_INTRO in first and "## Example 2" in first
    # the same random examples as plain few-shot
    plain = prepare(case("fs"))
    assert [e.item_id for e in prepared.few_shot_examples] == [e.item_id for e in plain.few_shot_examples]
    for example in prepared.few_shot_examples:
        assert example.specification_text in first


def test_few_shot_rag_uses_similarity_examples_as_turns_with_few_shot_k() -> None:
    prepared = prepare(case("fs_rag"), rag_k=5)  # few-shot k wins over rag k
    assert len(prepared.few_shot_examples) == FEW_SHOT_K
    assert prepared.rag_examples == []
    assert roles(prepared) == ["system", "user", "assistant", "user", "assistant", "user"]
    assert [e.selector for e in prepared.few_shot_examples] == ["lexical", "lexical"]
    scores = [e.score for e in prepared.few_shot_examples]
    assert scores == sorted(scores, reverse=True)
    assert prepared.index_version and prepared.index_version.startswith("inprocess:")


def test_few_shot_rag_cot_puts_similarity_examples_in_the_system_message() -> None:
    prepared = prepare(case("fs_rag_cot"))
    fs_rag = prepare(case("fs_rag"))
    assert prepared.examples_in_system and roles(prepared) == ["system", "user"]
    assert [e.item_id for e in prepared.few_shot_examples] == [e.item_id for e in fs_rag.few_shot_examples]


class _TraceSelector(FewShotSelector):
    def select(self, **kwargs):
        return [ExampleReference(specification_text="Spec A", diagram="[A] -- A_I", item_id="ds_a",
                                 diagram_id="v0_base", selector="random", reasoning="Think about A.")]


def test_examples_with_reasoning_traces_stay_turns_under_cot() -> None:
    executor = make_executor(PromptFormat.CHAT)
    executor.few_shot_selector = _TraceSelector()
    c = case("fs_cot")
    prepared = executor.prepare_prompt(replace(c.config(), few_shot_k=1), c.row.options)
    assert not prepared.examples_in_system
    assert roles(prepared) == ["system", "user", "assistant", "user"]
    assert prepared.request.messages[2].content == "<think>\nThink about A.\n</think>\n\n```plantuml\n[A] -- A_I\n```"
    assert EXAMPLES_INTRO not in prepared.request.messages[0].content


def test_cot_reminder_is_not_repeated_in_agentic_mode() -> None:
    c = case("cot")
    config = replace(c.config(), agentic=AgenticConfig(mode=AgenticMode.MODEL_TOOLS))
    system = make_executor(PromptFormat.CHAT).prepare_prompt(config, c.row.options).request.messages[0].content
    assert COT_REMINDER not in system
    assert "Execute as little tool calls as possible" in system


def test_free_text_specification_uses_an_ad_hoc_item() -> None:
    c = case("fs")
    config = replace(c.config(), dataset_item="")
    options = PromptingOptions(specification="A small library system where members borrow books.")
    prepared = make_executor(PromptFormat.CHAT).prepare_prompt(config, options)
    assert prepared.dataset_item.dataset_name == ""
    assert prepared.request.messages[-1].content == options.specification
    assert len(prepared.few_shot_examples) == FEW_SHOT_K
    assert prepared.excluded_item_ids == ()
    with pytest.raises(ValueError):
        make_executor(PromptFormat.CHAT).prepare_prompt(config, PromptingOptions())


def test_edited_specification_of_a_dataset_item_replaces_its_text() -> None:
    c = case("fs")
    prepared = prepare(c, specification="Edited text of the system.")
    assert prepared.request.messages[-1].content == "Edited text of the system."
    assert prepared.excluded_item_ids == (SOURCE_ITEM_ID,)


@pytest.mark.parametrize("backend", ["inprocess", "mcp"])
def test_agentic_prompt_names_only_the_available_tools(backend: str) -> None:
    from types import SimpleNamespace

    from uml_generator.inference.generation_executor import AgenticGenerationExecutor

    base = make_executor(PromptFormat.CHAT)
    names = (["all_checks", "syntax_check", "codebleu_check"] if backend == "inprocess"
             else ["search_specifications", "evaluate_diagram"])

    class Provider:
        def tool_specs(self, enabled_tools=None):
            return [SimpleNamespace(name=n) for n in names]

    executor = AgenticGenerationExecutor(
        dataset_store=base.dataset_store, prompt_builder=base.prompt_builder,
        provider_registry=base.provider_registry, few_shot_selector=base.few_shot_selector,
        retriever=base.retriever, tool_provider=Provider(),
    )
    c = case("fs")
    config = replace(c.config(), agentic=AgenticConfig(mode=AgenticMode.MODEL_TOOLS))
    system = executor.prepare_prompt(config, c.row.options).request.messages[0].content
    if backend == "inprocess":
        assert "search_" not in system and "evaluate_diagram" not in system and "list_metrics" not in system
        assert "You have access to tools: `all_checks`, `syntax_check`, `codebleu_check`." in system
        assert "You MUST call the tools to double-check" in system
    else:
        assert "Search tools (`search_specifications`) retrieve" in system and "search_diagrams" not in system
        assert "The evaluation tool (`evaluate_diagram`)" in system and "list_metrics" not in system
    # agentic off: the same executor renders the ICSA prompt (no tool text)
    off = executor.prepare_prompt(c.config(), c.row.options).request.messages[0].content
    assert off == make_executor(PromptFormat.CHAT).prepare_prompt(c.config(), c.row.options).request.messages[0].content
    assert "Tool Usage" not in off


def test_rag_cot_uses_the_few_shot_cot_layout_with_rag_selected_examples() -> None:
    """Under CoT the layout does not depend on how the examples were picked (random, few-shot
    similarity, RAG): RAG + CoT puts the rag.k retrieved examples into the system message."""
    prepared = prepare(case("rag_cot"))
    fs_rag_cot = prepare(case("fs_rag_cot"))
    assert prepared.examples_in_system and roles(prepared) == ["system", "user"]
    assert prepared.few_shot_examples == []
    assert [e.item_id for e in prepared.rag_examples] == [e.item_id for e in fs_rag_cot.few_shot_examples]
    assert "These are reference systems" not in prepared.request.messages[-1].content
    assert prepared.request.messages == fs_rag_cot.request.messages
