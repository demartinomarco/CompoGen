"""Opt-in, report-only probe (PLAN M8.3): can the llama-server endpoint combine GCD with native thinking?

The configuration rules (PLAN §3.5, `domains/constraints`) refuse GCD together with CoT, because a grammar
applied from the first token would constrain the reasoning text too. This probe asks the endpoint for a
PlantUML diagram with the ICSA grammar in four setups and reports, per setup, whether the request succeeded,
whether a reasoning section came back and whether the answer follows the grammar:

1. thinking off + grammar (baseline, what the service does today);
2. thinking on, no grammar (does the model think at all);
3. thinking on + grammar (does the server apply the grammar only after the reasoning section);
4. thinking on + lazy grammar triggered by ``@startuml`` (llama-server ``grammar_lazy`` / ``grammar_triggers``).

GCD + thinking "works" when setup 3 (or 4) returns a non-empty reasoning section **and** a grammar-valid
diagram. The probe never fails on the outcome (only on an unusable baseline) and changes nothing: relaxing the
constraint is the owner's decision. Run it on the KIT network (secrets and the URL are never printed):

    COMPOGEN_LIVE_TESTS=1 python -m pytest tests/m8_gcd_thinking_live_test.py -s -q
    # other model: COMPOGEN_GCD_TEST_MODEL=<model id>
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from uml_generator.env import load_project_env, normalize_openai_base_url

GRAMMAR = Path("resources/prompt/generation/grammar.gbnf")
SPEC = ("An online shop: a Catalog component offers a product interface used by a Cart component; "
        "a Payment component offers a payment interface used by the Cart.")
PROMPT = f"Write a UML component diagram in PlantUML for this system. Answer with the diagram only.\n\n{SPEC}"
CASES = [
    ("thinking off + grammar (baseline)", False, "grammar"),
    ("thinking on, no grammar", True, None),
    ("thinking on + grammar", True, "grammar"),
    ("thinking on + lazy grammar @startuml", True, "lazy"),
]


def _reasoning(message: Any) -> str:
    extra = getattr(message, "model_extra", None) or {}
    return str(extra.get("reasoning_content") or extra.get("reasoning") or "")


def _syntax_ok(text: str) -> bool:
    """The whole answer is a diagram of the restricted subset (what the grammar forces)."""
    from uml_generator.evalutation.single_diagram import check_syntax

    text = text.strip()
    return text.startswith("@startuml") and text.endswith("@enduml") and check_syntax(text).is_valid


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("COMPOGEN_LIVE_TESTS") != "1", reason="set COMPOGEN_LIVE_TESTS=1")
def test_report_gcd_with_thinking() -> None:
    from openai import OpenAI

    load_project_env()
    base_url = os.environ.get("LLAMA_CPP_BASE_URL")
    if not base_url:
        pytest.skip("LLAMA_CPP_BASE_URL is not configured")
    client = OpenAI(base_url=normalize_openai_base_url(base_url),
                    api_key=os.environ.get("LLAMA_CPP_API_KEY") or "none", timeout=600, max_retries=0)
    model = os.environ.get("COMPOGEN_GCD_TEST_MODEL", "qwen3.5-9b")
    grammar = GRAMMAR.read_text(encoding="utf-8")

    rows: list[tuple[str, str, int, bool]] = []
    for label, thinking, mode in CASES:
        body: dict[str, Any] = {"chat_template_kwargs": {"enable_thinking": thinking},
                                "reasoning_format": "deepseek", "seed": 21}
        if mode == "grammar":
            body["grammar"] = grammar
        elif mode == "lazy":
            body.update(grammar=grammar, grammar_lazy=True,
                        grammar_triggers=[{"type": 1, "value": "@startuml"}])  # 1 = word trigger
        try:
            response = client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": PROMPT}], temperature=0.3,
                max_tokens=6000, extra_body=body,
            )
            message = response.choices[0].message
            content = message.content or ""
            rows.append((label, f"ok ({response.choices[0].finish_reason})", len(_reasoning(message)),
                         _syntax_ok(content)))
        except Exception as exc:  # noqa: BLE001 - reported (e.g. HTTP 500 when the server refuses)
            status = getattr(exc, "status_code", None)
            rows.append((label, f"error {status or type(exc).__name__}", 0, False))

    if all(status == "error APIConnectionError" for _, status, _, _ in rows):
        pytest.skip("llama.cpp endpoint unreachable (on the KIT network only)")
    print(f"\nGCD + thinking probe, model {model}")
    print(f"{'setup':<40} {'request':<16} {'reasoning chars':>15}  grammar-valid diagram")
    for label, status, reasoning, valid in rows:
        print(f"{label:<40} {status:<16} {reasoning:>15}  {valid}")
    combined = [label for label, status, reasoning, valid in rows[2:] if status.startswith("ok") and reasoning
                and valid]
    print("Verdict:", f"GCD + thinking works ({'; '.join(combined)}): the PLAN §3.5 rule could be relaxed "
          "(owner's decision)" if combined else "GCD + thinking does not combine on this endpoint: keep the rule")

    assert rows[0][1].startswith("ok"), "the GCD baseline (thinking off + grammar) failed: check the endpoint"
