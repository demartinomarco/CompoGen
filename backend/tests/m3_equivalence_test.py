"""M3: the single-diagram functions reproduce the stored ICSA results (``results/generation/*.csv``).

``tests/golden/m3_icsa_sample.json`` is a seeded sample of 24 generated ICSA diagrams (every generator host,
parseable and non-parseable) with their stored syntax, CodeBLEU, heuristic, embedding and graph-similarity
values. The deterministic metrics are recomputed here; the model-based ones (embeddings and graph similarity
with the in-process Qwen3-Embedding-4B) are checked by the evidence script documented in
``docs/m3_evaluation.md``. The judge prompt is compared byte-for-byte with a prompt stored in the ICSA
LLM-calibration archive.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from uml_generator.evaluation_api.engine import find_item
from uml_generator.evaluation_api.metrics import (
    MetricConfig,
    evaluate_codebleu,
    evaluate_heuristics,
    evaluate_syntax,
)
from uml_generator.evalutation.heuristics import HEURISTIC_KEYS
from uml_generator.storage.dataset_store import get_dataset_store

GOLDEN = Path(__file__).parent / "golden"
SAMPLE = json.loads((GOLDEN / "m3_icsa_sample.json").read_text())["samples"]


def _reference(item_id: str, diagram_id: str) -> str:
    item = find_item(get_dataset_store(), item_id)
    return next(d.content for d in item.diagrams if d.make_diagram_id() == diagram_id)


def _same(a: float | None, b: float | None, rel: float = 1e-9) -> bool:
    if a is None or (isinstance(a, float) and math.isnan(a)):
        return b is None or (isinstance(b, float) and math.isnan(b))
    return b is not None and math.isclose(a, b, rel_tol=rel, abs_tol=1e-12)


@pytest.mark.parametrize("sample", SAMPLE, ids=lambda s: f"{s['group']}/{s['item_id']}")
def test_syntax_matches_icsa(sample: dict) -> None:
    outcome = evaluate_syntax(None, sample["diagram"])
    assert outcome.decision is sample["syntax"]["is_valid"]
    if not sample["syntax"]["is_valid"]:
        assert outcome.details["errors"] == [sample["syntax"]["error"]]


@pytest.mark.parametrize("sample", SAMPLE, ids=lambda s: f"{s['group']}/{s['item_id']}")
def test_codebleu_matches_icsa(sample: dict) -> None:
    for diagram_id, expected in sample["codebleu"].items():
        outcome = evaluate_codebleu(None, sample["diagram"], _reference(sample["item_id"], diagram_id))
        assert _same(expected, outcome.raw_value), (diagram_id, expected, outcome.raw_value)


@pytest.mark.parametrize("sample", [s for s in SAMPLE if s["syntax"]["is_valid"]], ids=lambda s: f"{s['group']}/{s['item_id']}")
def test_heuristics_match_icsa(sample: dict) -> None:
    outcome = evaluate_heuristics(None, sample["diagram"], cfg=MetricConfig(heuristics=list(HEURISTIC_KEYS)))
    for key, expected in sample["heuristics"].items():
        assert _same(expected, outcome.values[key]), (key, expected, outcome.values[key])


def test_sample_covers_every_host_and_both_outcomes() -> None:
    hosts = {s["group"].split("__")[0] for s in SAMPLE}
    assert hosts == {"llamacpp", "gemini", "mistral", "openai"}
    assert {s["syntax"]["is_valid"] for s in SAMPLE} == {True, False}


# prompt.txt of two cases of llm_calibration/llm_binary/llamacpp__Qwen3-14B-Q4_K_M
# (results/evaluation/evaluation_llm_calibration.tar.gz; the ICSA Qwen3 judges used the text prompt)
ICSA_PROMPT_CASES = {
    "intrinsic": {"reference_item": "se2_exams_20210726", "candidate_item": "se2_exams_20210726",
                  "reference": None, "candidate": "v1_base"},
    "extrinsic": {"reference_item": "se2_exams_20220214", "candidate_item": "se2_exams_20210726",
                  "reference": "v1_base", "candidate": "v0_base"},
}


@pytest.mark.parametrize("mode", ["intrinsic", "extrinsic"])
def test_judge_prompt_is_byte_identical_to_icsa(mode: str) -> None:
    from uml_generator.domains.models import PromptFormat
    from uml_generator.evaluation_api.judges import make_llamacpp_judge_config
    from uml_generator.inference.llm_evaluator import LLMEvaluator
    from uml_generator.presets.evaluation.llm_judge_configs import make_judge_prompt_builder

    expected = (GOLDEN / f"m3_icsa_judge_prompt_{mode}.txt").read_text(encoding="utf-8")
    case = ICSA_PROMPT_CASES[mode]
    config = make_llamacpp_judge_config("Qwen3-14B-Q4_K_M", prompt_format=PromptFormat.TEXT)
    evaluator = LLMEvaluator(prompt_builder=make_judge_prompt_builder(config.prompt_format), provider_registry=None)
    item = find_item(get_dataset_store(), case["reference_item"])
    request = evaluator.build_request(
        config,
        specification=item.specification_text,
        candidate=_reference(case["candidate_item"], case["candidate"]),
        eval_type=mode,
        reference=_reference(case["reference_item"], case["reference"]) if case["reference"] else None,
    )
    assert LLMEvaluator._serialize_request(request) == expected


@pytest.mark.parametrize("raw, decision", [("True", True), ("A: False", False), ("```True```", True), ("maybe", None)])
def test_judge_answer_parsing_is_the_icsa_one(raw: str, decision: bool | None) -> None:
    from uml_generator.inference.llm_evaluator import LLMEvaluator

    assert LLMEvaluator._parse_bool(raw) is decision
