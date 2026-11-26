"""Tests of the Jinja prompt builders with the generation templates.

Formerly a script that printed the rendered prompts; the byte-level ICSA regression is in
prompt_golden_test.py, these tests check the structure of the prompts.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from uml_generator.domains.models import (
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.prompts.builders import (
    JinjaChatPromptBuilder,
    JinjaTextPromptBuilder,
    PromptContext,
)

TEMPLATE_ROOT = Path(__file__).resolve().parents[1] / "resources" / "prompt" / "generation"

EXAMPLE_SPEC = (
    "Design a library management system. Members can search books, borrow books, and "
    "return books. Librarians manage inventory and member records."
)
EXAMPLE_DIAGRAM = "@startuml\n[Catalog] -- Search_I\n[Loans] --( Search_I\n@enduml"
TARGET_SPEC = "Design a parking system. Drivers book spots and pay at the exit."
GRAMMAR_MARKER = "*Backus-Naur Form* (BNF)"


@dataclass(frozen=True)
class Sample:
    id: int
    specifications: str
    component: str | None = None


SAMPLES = [
    Sample(id=1, specifications=EXAMPLE_SPEC, component=EXAMPLE_DIAGRAM),
    Sample(id=2, specifications=TARGET_SPEC),
]


def make_config(
    prompt_format: PromptFormat,
    *,
    supports_system_prompt: bool = True,
    grammar_prompting: bool = False,
) -> ModelConfig:
    return ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=prompt_format,
        model_host=ModelHost.OPENAI,
        model="test-model",
        few_shot_k=1,
        grammar_prompting=grammar_prompting,
        dataset_item="test-item",
        seed=42,
        supports_system_prompt=supports_system_prompt,
    )


def context(prompt_format: PromptFormat, samples: list[Sample] = SAMPLES) -> PromptContext:
    return PromptContext(
        task_type=TaskType.GENERATION,
        prompt_format=prompt_format,
        variables={"data": samples},
    )


@pytest.fixture
def text_builder() -> JinjaTextPromptBuilder:
    return JinjaTextPromptBuilder(
        template_path=TEMPLATE_ROOT / "completion.md.jinja",
        grammar_path=TEMPLATE_ROOT / "grammar.gbnf",
    )


@pytest.fixture
def chat_builder() -> JinjaChatPromptBuilder:
    return JinjaChatPromptBuilder(
        template_path=TEMPLATE_ROOT / "chat.jsonl.jinja",
        grammar_path=TEMPLATE_ROOT / "grammar.gbnf",
    )


def test_text_prompt_contains_examples_then_target(text_builder: JinjaTextPromptBuilder) -> None:
    request = text_builder.build(context(PromptFormat.TEXT), make_config(PromptFormat.TEXT))

    assert request.messages is None
    prompt = request.prompt_text
    assert prompt is not None
    assert EXAMPLE_SPEC in prompt and EXAMPLE_DIAGRAM in prompt and TARGET_SPEC in prompt
    assert prompt.index(EXAMPLE_SPEC) < prompt.index(EXAMPLE_DIAGRAM) < prompt.index(TARGET_SPEC)
    assert prompt == prompt.strip()


@pytest.mark.parametrize("prompt_format", [PromptFormat.TEXT, PromptFormat.CHAT])
def test_grammar_prompting_adds_the_grammar(
    prompt_format: PromptFormat,
    text_builder: JinjaTextPromptBuilder,
    chat_builder: JinjaChatPromptBuilder,
) -> None:
    builder = text_builder if prompt_format == PromptFormat.TEXT else chat_builder

    def render(grammar_prompting: bool) -> str:
        request = builder.build(
            context(prompt_format),
            make_config(prompt_format, grammar_prompting=grammar_prompting),
        )
        if request.prompt_text is not None:
            return request.prompt_text
        return "\n".join(message.content for message in request.messages or [])

    grammar = (TEMPLATE_ROOT / "grammar.gbnf").read_text(encoding="utf-8").strip()
    with_grammar, without_grammar = render(True), render(False)

    assert GRAMMAR_MARKER in with_grammar and grammar.splitlines()[0] in with_grammar
    assert GRAMMAR_MARKER not in without_grammar


def test_chat_prompt_with_system_message(chat_builder: JinjaChatPromptBuilder) -> None:
    request = chat_builder.build(context(PromptFormat.CHAT), make_config(PromptFormat.CHAT))

    assert request.prompt_text is None
    messages = request.messages or []
    assert [m.role for m in messages] == ["system", "user", "assistant", "user"]
    assert "component diagram" in messages[0].content
    assert messages[1].content == EXAMPLE_SPEC
    assert messages[2].content == f"```plantuml\n{EXAMPLE_DIAGRAM}\n```"
    assert messages[3].content == TARGET_SPEC


def test_chat_prompt_without_system_message(chat_builder: JinjaChatPromptBuilder) -> None:
    request = chat_builder.build(
        context(PromptFormat.CHAT),
        make_config(PromptFormat.CHAT, supports_system_prompt=False),
    )

    messages = request.messages or []
    assert [m.role for m in messages] == ["user", "assistant", "user"]
    # the instructions move into the first user turn; the others only carry the system id
    assert "component diagram" in messages[0].content
    assert messages[0].content.endswith(f"**System ID 1**\n\n{EXAMPLE_SPEC}")
    assert messages[2].content == f"**System ID 2**\n\n{TARGET_SPEC}"


def test_zero_shot_chat_prompt(chat_builder: JinjaChatPromptBuilder) -> None:
    request = chat_builder.build(
        context(PromptFormat.CHAT, [Sample(id=1, specifications=TARGET_SPEC)]),
        make_config(PromptFormat.CHAT),
    )

    assert [m.role for m in request.messages or []] == ["system", "user"]


def test_builders_reject_the_other_format(
    text_builder: JinjaTextPromptBuilder,
    chat_builder: JinjaChatPromptBuilder,
) -> None:
    with pytest.raises(ValueError, match="only supports TEXT"):
        text_builder.build(context(PromptFormat.CHAT), make_config(PromptFormat.CHAT))
    with pytest.raises(ValueError, match="only supports CHAT"):
        chat_builder.build(context(PromptFormat.TEXT), make_config(PromptFormat.TEXT))
