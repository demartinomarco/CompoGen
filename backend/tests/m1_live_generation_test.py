"""Opt-in live check of M1 against the owner's llama.cpp endpoint (`COMPOGEN_LIVE_TESTS=1`).

Few-shot + RAG + CoT (lexical) with `qwen3.5-9b` on one SE II item. Secrets and endpoint URLs are never
printed: the record keeps no base URL.
"""
from __future__ import annotations

import os

import pytest

from uml_generator.domains.contracts.generation import GenerationRequest
from uml_generator.env import load_project_env
from uml_generator.services.generation.engine import GenerationEngine
from uml_generator.storage.dataset_store import get_dataset_item

ITEM = "se2_exams_20200904"


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("COMPOGEN_LIVE_TESTS") != "1", reason="set COMPOGEN_LIVE_TESTS=1")
def test_live_fs_rag_cot_generation() -> None:
    load_project_env()
    if not os.environ.get("LLAMA_CPP_BASE_URL"):
        pytest.skip("LLAMA_CPP_BASE_URL is not configured")

    request = GenerationRequest.model_validate({
        "specification": get_dataset_item("se2_exams/20200904").specification_text,
        "source_item_id": ITEM,
        "model": {"host": "llamacpp", "model": "qwen3.5-9b"},
        "prompting": {
            "few_shot": {"enabled": True, "k": 1},
            "rag": {"enabled": True, "k": 1, "mode": "lexical"},
            "cot": {"enabled": True},
        },
        "decoding": {"temperature": 0.3, "max_tokens": 12000, "seed": 21},
    })
    record = GenerationEngine.create_default().generate(request)

    assert record.config.prompting.few_shot.selection.value == "lexical"
    assert [(e.role, e.selector.value) for e in record.examples] == [("few_shot", "lexical")]
    assert ITEM in record.excluded_item_ids and record.examples[0].item_id != ITEM
    assert [m["role"] for m in record.rendered_prompt.messages] == ["system", "user"]
    assert any(step.type == "thinking" for step in record.trace)
    assert record.diagram and "<think>" not in record.diagram
    assert "--" in record.diagram
    assert record.generation_info is not None and "base_url" not in record.generation_info
    assert record.token_usage.total_tokens > 0
