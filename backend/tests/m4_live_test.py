"""M4: optional live check of the MCP evaluate_diagram tool with the real remote embedder (COMPOGEN_LIVE_TESTS=1).

The llama.cpp endpoint is only reachable from the KIT network; elsewhere the test skips.
"""
from __future__ import annotations

import os

import pytest

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("COMPOGEN_LIVE_TESTS") != "1", reason="set COMPOGEN_LIVE_TESTS=1"),
]


def test_live_evaluate_diagram_over_mcp() -> None:
    import asyncio

    import httpx
    from mcp.shared.memory import create_connected_server_and_client_session

    from uml_generator.domains.contracts.agent import HIDDEN_CONTEXT_META_KEY
    from uml_generator.env import load_project_env
    from uml_generator.services.evaluation import app as evaluation_app
    from uml_generator.services.mcp import tools
    from uml_generator.services.mcp.app import create_mcp_server
    from uml_generator.storage.dataset_store import get_dataset_store

    load_project_env()
    base_url = os.environ.get("LLAMA_CPP_BASE_URL")
    if not base_url:
        pytest.skip("LLAMA_CPP_BASE_URL is not set")
    try:
        httpx.get(base_url.rstrip("/").removesuffix("/v1") + "/v1/models", timeout=5,
                  headers={"Authorization": f"Bearer {os.environ.get('LLAMA_CPP_API_KEY', '')}"})
    except httpx.HTTPError:
        pytest.skip("llama.cpp endpoint unreachable (KIT network only)")

    item = next(i for i in get_dataset_store().values() if i.make_item_id() == "se2_exams_20200904")
    diagram = next(d.content for d in item.diagrams if d.tag == "base")
    evaluation_app.set_engine(None)
    tools.set_transports(evaluation=httpx.ASGITransport(app=evaluation_app.app))

    async def run():
        async with create_connected_server_and_client_session(create_mcp_server()) as session:
            meta = {HIDDEN_CONTEXT_META_KEY: {"specification": item.specification_text,
                                              "exclude_item_ids": [item.make_item_id()]}}
            result = await session.call_tool(
                "evaluate_diagram", {"diagram": diagram, "metrics": ["syntax", "embedding_spec"]}, meta=meta)
            return result.structuredContent

    try:
        content = asyncio.run(run())
    finally:
        tools.set_transports()
    assert content["ok"], content
    by_id = {r["metric"]: r for r in content["results"]}
    assert by_id["syntax"]["passed"] is True
    assert by_id["embedding_spec"]["status"] == "ok", by_id["embedding_spec"]
