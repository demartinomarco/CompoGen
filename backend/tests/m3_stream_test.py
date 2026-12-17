"""E2: per-metric evaluation results streamed over SSE (engine, evaluation service, gateway relay)."""
from __future__ import annotations

import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from m3_engine_test import engine
from m3_support import DIAGRAM, FakeGraphSimilarity
from m5_support import EVAL, Downstream, make_client
from uml_generator.domains.contracts.evaluation import (
    EvaluationReportEvent,
    EvaluationRequest,
    EvaluationStartedEvent,
    MetricEvent,
    MetricId,
    MetricStatus,
)
from uml_generator.services.evaluation import app as service

SSE = {"Accept": "text/event-stream"}


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        payload = json.loads(fields["data"])
        assert payload["type"] == fields["event"]
        events.append(payload)
    return events


# --- engine ------------------------------------------------------------------------------------------


def test_stream_yields_started_each_metric_then_the_report() -> None:
    e = engine()
    request = EvaluationRequest(candidate=DIAGRAM, reference={"text": DIAGRAM},
                                metrics=[MetricId.SYNTAX, MetricId.GRAPH_SIMILARITY, MetricId.HEURISTICS])
    events = list(e.stream(request))
    assert isinstance(events[0], EvaluationStartedEvent)
    assert events[0].data.metrics == request.metrics
    metric_events = events[1:-1]
    assert all(isinstance(ev, MetricEvent) for ev in metric_events)
    assert sorted(ev.data.metric.value for ev in metric_events) == sorted(m.value for m in request.metrics)
    assert isinstance(events[-1], EvaluationReportEvent)
    report = events[-1].data
    # The final report keeps the request order and matches the per-metric events.
    assert [r.metric for r in report.results] == request.metrics
    streamed = {ev.data.metric: ev.data for ev in metric_events}
    assert all(streamed[r.metric] == r for r in report.results)
    assert report.id and report.created_at


def test_stream_sends_fast_metrics_before_slow_ones() -> None:
    gate = threading.Event()

    class SlowSimilarity(FakeGraphSimilarity):
        def compute_similarity_pair(self, *args):
            gate.wait(5)
            return super().compute_similarity_pair(*args)

    e = engine()
    e._graph_similarity_factory = lambda steps: SlowSimilarity()
    request = EvaluationRequest(candidate=DIAGRAM, reference={"text": DIAGRAM},
                                metrics=[MetricId.GRAPH_SIMILARITY, MetricId.SYNTAX])
    events = e.stream(request)
    assert isinstance(next(events), EvaluationStartedEvent)
    first = next(events)
    # Syntax is reported while graph similarity is still blocked.
    assert first.data.metric == MetricId.SYNTAX and not gate.is_set()
    gate.set()
    second = next(events)
    assert second.data.metric == MetricId.GRAPH_SIMILARITY and second.data.status == MetricStatus.OK
    assert isinstance(next(events), EvaluationReportEvent)


def test_stream_reports_timeouts_as_metric_errors() -> None:
    gate = threading.Event()

    class SlowSimilarity(FakeGraphSimilarity):
        def compute_similarity_pair(self, *args):
            gate.wait(5)
            return super().compute_similarity_pair(*args)

    e = engine()
    e._graph_similarity_factory = lambda steps: SlowSimilarity()
    request = EvaluationRequest(candidate=DIAGRAM, reference={"text": DIAGRAM},
                                metrics=[MetricId.SYNTAX, MetricId.GRAPH_SIMILARITY],
                                options={"metric_timeout_seconds": 0.2})
    try:
        events = list(e.stream(request))
    finally:
        gate.set()
    report = events[-1].data
    by_id = {r.metric: r for r in report.results}
    assert by_id[MetricId.SYNTAX].status == MetricStatus.OK
    assert by_id[MetricId.GRAPH_SIMILARITY].status == MetricStatus.ERROR
    assert by_id[MetricId.GRAPH_SIMILARITY].details["timeout"] is True
    assert len([ev for ev in events if isinstance(ev, MetricEvent)]) == 2


# --- evaluation service ------------------------------------------------------------------------------


@pytest.fixture
def client():
    service.set_engine(engine(embedding_model="embeddinggemma-2"))
    yield TestClient(service.app)
    service.set_engine(None)


def test_service_streams_with_accept_event_stream(client: TestClient) -> None:
    body = {"candidate": DIAGRAM, "metrics": ["syntax", "heuristics"]}
    response = client.post("/v1/evaluate", json=body, headers=SSE)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    assert [e["type"] for e in events][0] == "started"
    assert [e["type"] for e in events][-1] == "report"
    assert sorted(e["data"]["metric"] for e in events if e["type"] == "metric") == ["heuristics", "syntax"]
    # Same report shape as the JSON response.
    plain = client.post("/v1/evaluate", json=body).json()
    assert [r["metric"] for r in events[-1]["data"]["results"]] == [r["metric"] for r in plain["results"]]


def test_service_stream_input_errors_are_422(client: TestClient) -> None:
    response = client.post("/v1/evaluate", json={"candidate": DIAGRAM, "reference": {"item_id": "nope"}},
                           headers=SSE)
    assert response.status_code == 422 and "Unknown dataset item" in response.json()["detail"]


def test_service_stream_ends_with_an_error_event_when_the_engine_fails(client: TestClient) -> None:
    e = engine()

    def broken(*_args, **_kwargs):
        yield from ()
        raise RuntimeError("boom")

    e.stream = broken
    service.set_engine(e)
    events = parse_sse(client.post("/v1/evaluate", json={"candidate": DIAGRAM}, headers=SSE).text)
    assert events == [{"type": "error", "data": {"message": "The evaluation failed.",
                                                "error_type": "RuntimeError", "status_code": 500}}]


# --- gateway -----------------------------------------------------------------------------------------


def test_gateway_relays_the_evaluation_stream(tmp_path) -> None:
    downstream = Downstream()
    frames = [b'event: started\ndata: {"type": "started", "data": {"metrics": ["syntax"]}}\n\n',
              b'event: metric\ndata: {"type": "metric", "data": {"metric": "syntax"}}\n\n']

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["accept"] == "text/event-stream"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b"".join(frames))

    downstream.on("POST", f"{EVAL}/v1/evaluate", handler)
    with make_client(tmp_path, downstream) as gateway:
        with gateway.stream("POST", "/v1/evaluate", json={"candidate": "x"}, headers=SSE) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            assert b"".join(response.iter_bytes()) == b"".join(frames)
