"""Tests of the parser that turns a rendered chat template into chat messages.

These tests used to cover `uml_generator.utils.chat_message.Message.parse_rendered_template`,
which parsed `<system>/<user>/<assistant>` tags. That module no longer exists: chat templates
now render one JSON object per line (`chat.jsonl.jinja`), parsed by
`JinjaChatPromptBuilder._parse_jsonl_messages` into `ChatMessage`s. The tests below cover the
same concerns (roles, order, whitespace, markdown content, invalid input) for the current parser.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from uml_generator.domains.inference import ChatMessage
from uml_generator.prompts.builders import JinjaChatPromptBuilder


@pytest.fixture
def builder() -> JinjaChatPromptBuilder:
    return JinjaChatPromptBuilder(template_path=Path("unused.jsonl.jinja"))


def jsonl(*messages: tuple[str, str]) -> str:
    return "\n".join(json.dumps({"role": role, "content": content}) for role, content in messages)


def test_parses_each_role(builder: JinjaChatPromptBuilder) -> None:
    messages = builder._parse_jsonl_messages(
        jsonl(("system", "sys"), ("user", "hello"), ("assistant", "true"))
    )

    assert messages == [
        ChatMessage(role="system", content="sys"),
        ChatMessage(role="user", content="hello"),
        ChatMessage(role="assistant", content="true"),
    ]


def test_preserves_order_of_multiple_turns(builder: JinjaChatPromptBuilder) -> None:
    messages = builder._parse_jsonl_messages(
        jsonl(
            ("system", "instructions"),
            ("user", "q1"),
            ("assistant", "false"),
            ("user", "q2"),
            ("assistant", "true"),
        )
    )

    assert [m.role for m in messages] == ["system", "user", "assistant", "user", "assistant"]
    assert [m.content for m in messages] == ["instructions", "q1", "false", "q2", "true"]


def test_skips_blank_lines_and_surrounding_whitespace(builder: JinjaChatPromptBuilder) -> None:
    rendered = "\n\n   " + jsonl(("user", "hello")) + "   \n\n" + jsonl(("assistant", "ok")) + "\n"

    messages = builder._parse_jsonl_messages(rendered)

    assert [(m.role, m.content) for m in messages] == [("user", "hello"), ("assistant", "ok")]


def test_keeps_inner_newlines_and_markdown(builder: JinjaChatPromptBuilder) -> None:
    content = (
        "## Title\n\nLine 1\n        Line 2\n\n"
        "```plantuml\n@startuml\n[A] -- I\n@enduml\n```"
    )

    (message,) = builder._parse_jsonl_messages(jsonl(("user", content)))

    assert message.content == content


def test_content_is_not_stripped(builder: JinjaChatPromptBuilder) -> None:
    (message,) = builder._parse_jsonl_messages(jsonl(("user", "  padded  ")))

    assert message.content == "  padded  "


@pytest.mark.parametrize(
    "rendered, error",
    [
        ('{"role": "user", "content": "unterminated}', "Invalid chat template output at line 1"),
        ('{"content": "no role"}', "Invalid chat message role at line 1"),
        ('{"role": "user", "content": 3}', "Invalid chat message content at line 1"),
        ('{"role": "user"}', "Invalid chat message content at line 1"),
    ],
)
def test_rejects_invalid_lines(builder: JinjaChatPromptBuilder, rendered: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        builder._parse_jsonl_messages(rendered)


def test_reports_the_line_number(builder: JinjaChatPromptBuilder) -> None:
    rendered = jsonl(("user", "ok")) + "\nnot json"

    with pytest.raises(ValueError, match="line 2"):
        builder._parse_jsonl_messages(rendered)


def test_no_messages_is_an_error(builder: JinjaChatPromptBuilder) -> None:
    with pytest.raises(ValueError, match="produced no messages"):
        builder._parse_jsonl_messages("\n  \n")
