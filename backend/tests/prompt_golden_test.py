"""ICSA prompt regression test (PLAN §1.1, §2.3).

With CoT, RAG and agentic mode off, the prompts rendered with the current templates must be
byte-identical to the ICSA ones. The golden files in tests/golden/prompts/ were rendered from the
`dev-icsa` templates by tests/golden/make_prompt_goldens.py. The llama.cpp ones also match the
`prompt.txt` of the corresponding runs in results.tar.gz.
"""
from __future__ import annotations

import pytest

from prompt_golden_support import PROMPT_CASES, PromptCase, render_prompt
from uml_generator.domains.models import PromptFormat

AGENTIC_GUIDELINE = "**Tool Usage:** You have access to tools. Search tools (`search_specifications`, `search_diagrams`)"
AGENTIC_FINAL_RESPONSE = "**Final Response Formatting constraints:**"
AGENTIC_CHAT_SENTENCE = "Execute as little tool calls as possible"


def test_golden_files_cover_the_matrix() -> None:
    assert len(PROMPT_CASES) == 32
    missing = [case.name for case in PROMPT_CASES if not case.golden_path.is_file()]
    assert missing == []


@pytest.mark.parametrize("case", PROMPT_CASES, ids=lambda case: case.name)
def test_prompt_matches_icsa_golden(case: PromptCase) -> None:
    expected = case.golden_path.read_text(encoding="utf-8")

    assert render_prompt(case) == expected


@pytest.mark.parametrize(
    "case",
    [
        case
        for case in PROMPT_CASES
        if case.prompt_format == PromptFormat.CHAT and case.few_shot_k in (0, 2)
    ],
    ids=lambda case: case.name,
)
def test_agentic_chat_prompt_adds_tool_usage_guidelines(case: PromptCase) -> None:
    plain = render_prompt(case)
    agentic = render_prompt(case, agentic=True)

    for text in (AGENTIC_GUIDELINE, AGENTIC_FINAL_RESPONSE, AGENTIC_CHAT_SENTENCE):
        assert text not in plain
        assert text in agentic


@pytest.mark.parametrize(
    "case",
    [case for case in PROMPT_CASES if case.prompt_format == PromptFormat.TEXT],
    ids=lambda case: case.name,
)
def test_text_prompt_ignores_agentic_mode(case: PromptCase) -> None:
    # Agentic mode needs chat tool calls; the completion template has no agentic branch.
    assert render_prompt(case, agentic=True) == render_prompt(case)
