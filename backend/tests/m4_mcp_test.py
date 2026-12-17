"""M4: MCP server (tools over the real search / evaluation apps), hidden context and server-side exclusion,
the MCP client adapter in the agentic executor, and the service wiring."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from m1_generation_service_test import ITEM, make_engine, payload, sse_events
from m2_search_support import make_service
from m3_engine_test import engine as eval_engine
from m3_support import DIAGRAM
from uml_generator.domains.contracts.agent import AGENT_TOOL_IDS, HIDDEN_CONTEXT_META_KEY
from uml_generator.domains.contracts.generation import GenerationRecord
from uml_generator.domains.inference import ToolCall
from uml_generator.inference.clients.agentic_tools import AgenticRunState
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.inference.diagram_tools.context import DiagramToolContext
from uml_generator.inference.mcp_tool_provider import McpToolProvider, simplify_schema, tool_provider_from_env
from uml_generator.services.evaluation import app as evaluation_app
from uml_generator.services.generation import app as generation_app
from uml_generator.services.mcp import tools
from uml_generator.services.mcp.app import create_app, create_mcp_server
from uml_generator.services.search import app as search_app
from uml_generator.storage.dataset_store import get_dataset_store

BACKEND_ROOT = Path(__file__).resolve().parents[1]
HIDDEN_FIELDS = {"exclude_item_ids", "specification", "session_id", "allowed_metrics", "reference_diagram"}


@pytest.fixture
def services():
    """MCP tools wired to the real search app (dataset items, in-memory index) and evaluation app (fake models)."""
    search = make_service(list(get_dataset_store().values()))
    search_app.app.dependency_overrides[search_app.get_search_service] = lambda: search
    evaluation_app.set_engine(eval_engine(embedding_model="embeddinggemma-2"))
    tools.set_transports(search=httpx.ASGITransport(app=search_app.app),
                         evaluation=httpx.ASGITransport(app=evaluation_app.app))
    yield
    tools.set_transports()
    evaluation_app.set_engine(None)
    search_app.app.dependency_overrides.clear()


def call(name: str, arguments: dict, hidden: dict | None = None) -> dict:
    async def run():
        async with create_connected_server_and_client_session(create_mcp_server()) as session:
            meta = {HIDDEN_CONTEXT_META_KEY: hidden} if hidden is not None else None
            result = await session.call_tool(name, arguments, meta=meta)
            assert not result.isError, result.content
            return result.structuredContent
    return asyncio.run(run())


def list_tools() -> list:
    async def run():
        async with create_connected_server_and_client_session(create_mcp_server()) as session:
            return (await session.list_tools()).tools
    return asyncio.run(run())


# --- server: schemas and tools -----------------------------------------------------------------------


def test_tool_schemas_hide_the_context() -> None:
    listed = list_tools()
    assert [t.name for t in listed] == list(AGENT_TOOL_IDS)
    for tool in listed:
        assert not HIDDEN_FIELDS & set(tool.inputSchema.get("properties", {})), tool.name
        assert "ctx" not in tool.inputSchema.get("properties", {})
        assert not {"reference_item_id", "reference", "item_id"} & set(tool.inputSchema.get("properties", {}))
    schema = simplify_schema(next(t for t in listed if t.name == "search_diagrams").inputSchema)
    assert "anyOf" not in json.dumps(schema) and "title" not in schema
    assert schema["properties"]["mode"]["enum"] == ["semantic", "structural"]


def test_search_specifications_enforces_the_hidden_exclusion(services) -> None:
    open_result = call("search_specifications", {"query": "exam session students grades", "k": 3})
    assert open_result["ok"] and open_result["kind"] == "search_results"
    assert open_result["hits"][0]["item_id"] == ITEM
    hit = open_result["hits"][0]
    assert hit["specification"] and hit["diagram"].startswith("@startuml") and isinstance(hit["score"], float)
    assert len(hit["specification"]) <= tools.SPEC_CHARS + 40

    # the LLM tries to override the exclusion with an extra argument: dropped, the item stays excluded
    hidden = {"exclude_item_ids": [ITEM], "session_id": "s1"}
    result = call("search_specifications", {"query": "exam session students grades", "k": 3,
                                            "exclude_item_ids": []}, hidden)
    assert result["ok"] and ITEM not in {h["item_id"] for h in result["hits"]}
    assert len(result["hits"]) == 3


def test_search_diagrams(services) -> None:
    diagram = next(d.content for d in next(i for i in get_dataset_store().values()
                                          if i.make_item_id() == ITEM).diagrams if d.tag == "base")
    result = call("search_diagrams", {"query_diagram": f"```plantuml\n{diagram}\n```", "k": 2},
                  {"exclude_item_ids": [ITEM]})
    assert result["ok"] and result["mode"] == "semantic" and len(result["hits"]) == 2
    assert ITEM not in {h["item_id"] for h in result["hits"]}
    assert all(h["diagram"].startswith("@startuml") and h["diagram_id"].endswith("_base") for h in result["hits"])
    text = call("search_diagrams", {"query_text": "exams", "mode": "structural"})
    assert text["ok"] is False and "allowed" in text["error"]
    assert call("search_diagrams", {})["ok"] is False


def test_exclusion_is_enforced_even_if_the_search_service_ignores_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/items/"):
            item = request.url.path.rsplit("/", 1)[1]
            return httpx.Response(200, json={"item_id": item, "dataset": "d", "title": item, "specification": "S",
                                             "diagrams": [{"diagram_id": "v0_base", "content": "@startuml\n@enduml"}]})
        hits = [{"id": i, "item_id": i, "dataset": "d", "kind": "specification", "title": i, "score": 0.123456}
                for i in ("leak", "ok1", "ok2")]
        return httpx.Response(200, json={"mode": "lexical", "hits": hits})

    tools.set_transports(search=httpx.MockTransport(handler))
    try:
        result = call("search_specifications", {"query": "q", "k": 5}, {"exclude_item_ids": ["leak"]})
    finally:
        tools.set_transports()
    assert [h["item_id"] for h in result["hits"]] == ["ok1", "ok2"] and result["hits"][0]["score"] == 0.123


def test_evaluate_diagram_uses_the_hidden_specification(services) -> None:
    spec = next(i for i in get_dataset_store().values() if i.make_item_id() == ITEM).specification_text
    result = call("evaluate_diagram", {"diagram": DIAGRAM}, {"specification": spec})
    assert result["ok"] and result["kind"] == "evaluation"
    by_id = {r["metric"]: r for r in result["results"]}
    assert by_id["syntax"]["passed"] is True
    assert by_id["embedding_spec"]["status"] == "ok"  # the spec arrived without the LLM passing it
    assert by_id["llm_judge_spec"]["status"] == "ok"
    assert "embedding_reference" not in by_id and "graph_similarity" not in by_id  # no user reference
    # G20: the metrics=None default does not request the extrinsic metrics at
    # all, so none is reported as ignored for lack of a reference.
    assert not result.get("ignored_metrics")
    assert "reference" not in result
    assert len(by_id["heuristics"]["heuristics"]) == 11

    only = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["syntax", "codebleu", "bogus"]},
                {"allowed_metrics": ["syntax", "heuristics"]})
    assert [r["metric"] for r in only["results"]] == ["syntax"]
    assert [i["metric"] for i in only["ignored_metrics"]] == ["codebleu", "bogus"]
    default = call("evaluate_diagram", {"diagram": DIAGRAM}, {"allowed_metrics": ["syntax", "heuristics"]})
    assert [r["metric"] for r in default["results"]] == ["syntax", "heuristics"]


def test_evaluate_diagram_default_excludes_reference_metrics(services) -> None:
    # G20: metrics=None resolves to the default suite without the extrinsic
    # metrics even when a reference is attached — the agent asks explicitly.
    ref = {"reference_diagram": f"```plantuml\n{DIAGRAM}\n```"}
    result = call("evaluate_diagram", {"diagram": DIAGRAM}, ref)
    assert result["ok"]
    by_id = {r["metric"] for r in result["results"]}
    assert not {"embedding_reference", "llm_judge_reference", "graph_similarity"} & by_id
    # ... but an explicit request still runs against the attached reference.
    explicit = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["codebleu"]}, ref)
    assert "codebleu" in {r["metric"] for r in explicit["results"]}


def test_evaluate_diagram_compares_only_against_the_user_reference(services) -> None:
    other = next(i.make_item_id() for i in get_dataset_store().values() if i.make_item_id() != ITEM)
    # no dataset item can be a reference: the argument is not in the schema and is dropped
    result = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["codebleu"], "reference_item_id": other})
    assert result["ok"] is False and result["ignored_metrics"][0]["metric"] == "codebleu"
    assert "reference diagram" in result["ignored_metrics"][0]["reason"]
    # the user's reference (hidden context) enables the extrinsic metrics
    with_ref = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["syntax", "codebleu"]},
                    {"reference_diagram": f"```plantuml\n{DIAGRAM}\n```"})
    assert with_ref["ok"] and with_ref["reference"] == "user" and "ignored_metrics" not in with_ref
    codebleu = next(r for r in with_ref["results"] if r["metric"] == "codebleu")
    assert codebleu["status"] == "ok" and isinstance(codebleu["value"], float)
    listed = call("list_metrics", {}, {"reference_diagram": DIAGRAM})
    assert "(available for this generation)" in listed["note"]


def test_list_metrics_and_unavailable_services(monkeypatch) -> None:
    monkeypatch.delenv("EVALUATION_SERVICE_URL", raising=False)
    monkeypatch.delenv("SEARCH_SERVICE_URL", raising=False)
    result = call("list_metrics", {}, {"allowed_metrics": ["syntax", "embedding_spec"]})
    assert result["ok"] and [m["id"] for m in result["metrics"]] == ["syntax", "embedding_spec"]  # static fallback
    assert len(call("list_metrics", {})["metrics"]) == 8
    failed = call("search_specifications", {"query": "q"})
    assert failed == {"ok": False, "error": "The search service is not configured."}

    def broken(_request):
        raise httpx.ConnectError("connection refused to http://secret-host:9/")
    tools.set_transports(evaluation=httpx.MockTransport(broken))
    try:
        result = call("evaluate_diagram", {"diagram": DIAGRAM})
    finally:
        tools.set_transports()
    assert result["ok"] is False and "unreachable" in result["error"] and "secret-host" not in result["error"]


def test_service_app_keeps_health_and_serves_mcp() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/health").json()["service"] == "mcp"
        response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                               headers={"Accept": "application/json, text/event-stream"})
        assert response.status_code == 200
        assert [t["name"] for t in response.json()["result"]["tools"]] == list(AGENT_TOOL_IDS)


# --- client adapter ----------------------------------------------------------------------------------


def memory_provider() -> McpToolProvider:
    server = create_mcp_server()
    return McpToolProvider(session_factory=lambda: create_connected_server_and_client_session(server))


def test_adapter_specs_and_hidden_context(services) -> None:
    provider = memory_provider()
    specs = provider.tool_specs()
    assert [s.name for s in specs] == list(AGENT_TOOL_IDS)
    assert [s.name for s in provider.tool_specs(["evaluate_diagram"])] == ["evaluate_diagram"]
    with pytest.raises(ValueError, match="all_checks"):
        provider.tool_specs(["all_checks"])
    context = DiagramToolContext(exclude_item_ids=(ITEM,), session_id="s", specification="spec")
    result = provider.execute("search_specifications",
                              {"query": "exam session students", "exclude_item_ids": [], "k": 2}, context, "c1")
    assert result.call_id == "c1" and result.content["ok"]
    assert ITEM not in {h["item_id"] for h in result.content["hits"]}
    unknown = provider.execute("nope", {}, context)
    assert unknown.content["ok"] is False
    invalid = provider.execute("search_specifications", {"query": ""}, context)
    assert invalid.content["ok"] is False


def test_tool_provider_from_env(monkeypatch) -> None:
    monkeypatch.setenv("AGENTIC_TOOL_BACKEND", "mcp")
    monkeypatch.setenv("MCP_SERVICE_URL", "http://mcp:8000/mcp")
    assert isinstance(tool_provider_from_env(), McpToolProvider)
    monkeypatch.setenv("AGENTIC_TOOL_BACKEND", "bogus")
    with pytest.raises(ValueError):
        tool_provider_from_env()
    monkeypatch.delenv("AGENTIC_TOOL_BACKEND")
    assert type(tool_provider_from_env()).__name__ == "DiagramToolProvider"  # CLI default: in-process
    assert type(tool_provider_from_env("mcp")).__name__ == "McpToolProvider"


class ToolCallingClient(InferenceClient):
    """A fake LLM: searches (trying to re-enable the target), evaluates its draft, then answers."""

    def __init__(self) -> None:
        self.tools = None
        self.results = []

    def generate_with_tools(self, config, request, *, tools, tool_executor, max_tool_iterations):
        self.tools = [t.name for t in tools]
        state = AgenticRunState()
        calls = [
            ToolCall("call_1", "search_specifications",
                     {"query": "exam session students grades", "k": 3, "exclude_item_ids": []}),
            ToolCall("call_2", "evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["syntax", "embedding_spec"]}),
        ]
        for c in calls:
            state.record_tool_call(call_id=c.call_id, name=c.name, arguments=c.arguments)
            result = tool_executor(c)
            self.results.append(result)
            state.record_tool_result(result)
        return state.finish(final_text=f"```plantuml\n{DIAGRAM}\n```")

    def generate(self, config, request):
        raise AssertionError("agentic runs use generate_with_tools")

    def generation_info(self):
        return None


def test_executor_runs_tools_through_the_mcp_adapter(services) -> None:
    fake = ToolCallingClient()
    engine = make_engine(fake)
    provider = memory_provider()
    service = engine.service
    service.chat_executor.tool_provider = provider
    generation_app.app.dependency_overrides[generation_app.get_engine] = lambda: engine
    try:
        body = {**payload(), "agentic": {"enabled": True, "metrics": ["syntax", "embedding_spec"]}}
        response = TestClient(generation_app.app).post(
            "/v1/generate", json=body, headers={"Accept": "text/event-stream"})
    finally:
        generation_app.app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    events = sse_events(response.text)
    types = [e.type for e in events]
    assert types.count("tool_call") == 2 and types.count("tool_result") == 2 and types[-1] == "record"
    assert fake.tools == list(AGENT_TOOL_IDS)

    search_result = next(e for e in events if e.type == "tool_result").data.content
    assert search_result.name == "search_specifications" and search_result.success
    assert search_result.response["kind"] == "search_results"
    assert ITEM not in {h["item_id"] for h in search_result.response["hits"]}  # target excluded

    record = GenerationRecord.model_validate(events[-1].data.record.model_dump())
    evaluation = [s for s in record.trace if s.type == "tool_result"][1].result
    assert evaluation["kind"] == "evaluation" and [r["metric"] for r in evaluation["results"]] == [
        "syntax", "embedding_spec"]
    assert record.diagram == DIAGRAM
    assert record.output_rule == "final_answer"
    selected = [e for e in events if e.type == "status" and e.data.stage.value == "output_selected"]
    assert len(selected) == 1 and selected[0].data.rule == "final_answer"
    # the prompt describes the MCP tools (agentic branch) and the adapter's instructions
    prompt = "\n".join(m["content"] for m in record.rendered_prompt.messages)
    assert "`search_specifications`" in prompt and "evaluate_diagram" in prompt


def _evaluation(valid: bool) -> dict:
    return {"ok": True, "kind": "evaluation", "results": [{"metric": "syntax", "status": "ok", "passed": valid}]}


def _run_state(results: list[tuple[str, str, dict]], final_text: str | None):
    from uml_generator.domains.inference import StopReason, ToolResult

    state = AgenticRunState()
    for i, (name, diagram, content) in enumerate(results):
        state.record_tool_call(call_id=f"c{i}", name=name, arguments={"diagram": diagram})
        state.record_tool_result(ToolResult(call_id=f"c{i}", name=name, content=content))
    state.set_stop_reason(StopReason.STOP)
    return state.finish(final_text=final_text)


def test_mcp_output_selection_rule() -> None:
    a, b = DIAGRAM, DIAGRAM.replace("Web Frontend", "Mobile App")
    final = _run_state([("evaluate_diagram", a, _evaluation(True))], f"Done:\n```plantuml\n{b}\n```")
    assert final.finalOutputSource == "final_answer" and b in final.finalOutput and not final.finalOutputBestEffort
    # no diagram in the final answer: the last candidate that evaluate_diagram found syntactically valid
    valid = _run_state([("evaluate_diagram", a, _evaluation(True)), ("evaluate_diagram", b, _evaluation(False))],
                       "I am done.")
    assert valid.finalOutputSource == "last_valid_evaluated_candidate" and valid.finalOutput == a
    # none valid: the last candidate
    last = _run_state([("evaluate_diagram", a, _evaluation(False)), ("evaluate_diagram", b, {"ok": False})],
                      "I am done.")
    assert last.finalOutputSource == "last_candidate" and last.finalOutput == b
    # in-process tools keep the original rule (incl. the syntax_check fallback)
    legacy = _run_state([("syntax_check", a, {"ok": True, "is_valid": True})], None)
    assert legacy.finalOutputSource.startswith("best_effort_") and legacy.finalOutput == a
    legacy_stop = _run_state([("syntax_check", a, {"ok": True, "is_valid": True})], "I am done.")
    assert legacy_stop.finalOutputSource == "model_stop"


def test_stale_diagram_tools_module_is_gone() -> None:
    assert not (BACKEND_ROOT / "src/uml_generator/inference/diagram_tools.py").exists()
    spec = importlib.util.find_spec("uml_generator.inference.diagram_tools")
    assert spec is not None and spec.submodule_search_locations  # the package


def test_capabilities_list_agent_tools_and_metrics() -> None:
    from uml_generator.domains.constraints import CapabilitiesResponse

    fields = CapabilitiesResponse.model_fields
    tools_default = fields["agent_tools"].default_factory()
    assert [t.id for t in tools_default] == list(AGENT_TOOL_IDS)
    metrics = fields["agent_metrics"].default_factory()
    assert [m.id.value for m in metrics if not m.needs_user_reference] == [
        "syntax", "embedding_spec", "llm_judge_spec", "heuristics"]
    extrinsic = [m for m in metrics if m.needs_user_reference]
    assert {m.id.value for m in extrinsic} == {
        "codebleu", "embedding_reference", "llm_judge_reference", "graph_similarity"}
    assert all("reference diagram" in m.note for m in extrinsic)


def test_user_reference_reaches_the_tools_only_through_the_hidden_context() -> None:
    from uml_generator.domains.config_mapping import to_prompting_options
    from uml_generator.domains.contracts.generation import GenerationRequest
    from uml_generator.inference.mcp_tool_provider import hidden_context_of

    body = {**payload(), "agentic": {"enabled": True, "reference_diagram": DIAGRAM}}
    options = to_prompting_options(GenerationRequest.model_validate(body))
    assert options.agentic_reference_diagram == DIAGRAM
    context = DiagramToolContext(reference_diagram="@startuml\n[Target]\n@enduml",
                                 user_reference_diagram=options.agentic_reference_diagram)
    assert hidden_context_of(context).reference_diagram == DIAGRAM  # never the target's own diagram
    assert hidden_context_of(DiagramToolContext(reference_diagram="target")).reference_diagram is None
    with pytest.raises(ValueError):
        GenerationRequest.model_validate({**payload(), "agentic": {"reference_diagram": "x" * 50_001}})


# --- streamable HTTP end to end ----------------------------------------------------------------------


def test_adapter_over_streamable_http(services) -> None:
    import uvicorn

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        provider = McpToolProvider(f"http://127.0.0.1:{port}/mcp")
        assert [s.name for s in provider.tool_specs()] == list(AGENT_TOOL_IDS)
        result = provider.execute("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["syntax"]},
                                  DiagramToolContext(session_id="s"))
        assert result.content["ok"] and result.content["results"][0]["passed"] is True
    finally:
        server.should_exit = True
        thread.join(timeout=10)
