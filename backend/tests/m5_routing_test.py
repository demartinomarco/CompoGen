"""M5 gateway: routing to mocked downstream services (incl. SSE pass-through) and rate limits."""
from __future__ import annotations

import json

import httpx
import pytest

from m5_support import (
    EVAL,
    GEN,
    SEARCH,
    VALID_REQUEST,
    Downstream,
    admin_headers,
    make_client,
    make_user,
    record,
)


@pytest.fixture
def downstream() -> Downstream:
    return Downstream()


@pytest.fixture
def client(tmp_path, downstream):
    with make_client(tmp_path, downstream) as c:
        yield c


# --- generation -------------------------------------------------------------------------------------


def test_generate_forwards_json(client, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/generate", record())
    response = client.post("/v1/generate", json=VALID_REQUEST)
    assert response.status_code == 200
    assert response.json()["diagram"].startswith("@startuml")
    assert downstream.body() == VALID_REQUEST  # forwarded as sent (unset fields stay unset)


def test_generate_validates_constraints_before_forwarding(client, downstream) -> None:
    bad = {**VALID_REQUEST, "model": {"host": "openai", "model": "does-not-exist"}}
    response = client.post("/v1/generate", json=bad)
    assert response.status_code == 422
    assert response.json()["violations"][0]["rule"] == "model_known"
    assert downstream.requests == []


def test_generate_passes_downstream_errors_through(client, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/generate",
                  lambda _r: httpx.Response(422, json={"violations": [{"rule": "x"}], "adjustments": []}))
    response = client.post("/v1/generate", json=VALID_REQUEST)
    assert response.status_code == 422 and response.json()["violations"][0]["rule"] == "x"


def test_generate_sse_pass_through(client, downstream) -> None:
    events = [b"event: thinking\ndata: {\"content\": \"hm\"}\n\n",
              b"event: output\ndata: {\"content\": \"@startuml\"}\n\n",
              b"event: done\ndata: {}\n\n"]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["accept"] == "text/event-stream"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=b"".join(events))

    downstream.on("POST", f"{GEN}/v1/generate", handler)
    with client.stream("POST", "/v1/generate", json=VALID_REQUEST,
                       headers={"Accept": "text/event-stream"}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"
        body = b"".join(response.iter_bytes())
    assert body == b"".join(events)


def test_generate_sse_relays_a_streamed_body(client, downstream) -> None:
    async def chunks():
        for i in range(3):
            yield f"event: thinking\ndata: {{\"i\": {i}}}\n\n".encode()

    downstream.on("POST", f"{GEN}/v1/generate",
                  lambda _r: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=chunks()))
    with client.stream("POST", "/v1/generate", json=VALID_REQUEST,
                       headers={"Accept": "text/event-stream"}) as response:
        text = "".join(response.iter_text())
    assert text.count("event: thinking") == 3 and '"i": 2' in text


def test_generate_sse_interrupted_stream_ends_with_an_error_event(client, downstream) -> None:
    async def chunks():
        yield b"id: 1\nevent: status\ndata: {\"type\": \"status\", \"data\": {}}\n\n"
        yield b"id: 2\nevent: output\ndata: {\"type\": \"out"  # truncated frame
        raise httpx.ReadError("connection reset")

    downstream.on("POST", f"{GEN}/v1/generate",
                  lambda _r: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=chunks()))
    with client.stream("POST", "/v1/generate", json=VALID_REQUEST,
                       headers={"Accept": "text/event-stream"}) as response:
        frames = [f for f in "".join(response.iter_text()).split("\n\n") if f]
    assert len(frames) == 2 and "event: output" not in frames[1]  # the partial frame is dropped
    event, data = frames[1].split("\n")
    assert event == "event: error"
    payload = json.loads(data.removeprefix("data: "))
    assert payload["type"] == "error" and payload["data"]["error_type"] == "UpstreamError"


def test_generate_sse_error_is_returned_as_json(client, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/generate", lambda _r: httpx.Response(500, json={"detail": "boom"}))
    response = client.post("/v1/generate", json=VALID_REQUEST, headers={"Accept": "text/event-stream"})
    assert response.status_code == 500 and response.json() == {"detail": "boom"}


def test_unreachable_and_slow_services(tmp_path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/metrics":
            raise httpx.ReadTimeout("slow", request=request)
        raise httpx.ConnectError("refused", request=request)

    with make_client(tmp_path, refuse) as c:  # type: ignore[arg-type]
        response = c.post("/v1/generate", json=VALID_REQUEST)
        assert response.status_code == 503 and "generation" in response.json()["detail"]
        assert c.post("/v1/generate", json=VALID_REQUEST,
                      headers={"Accept": "text/event-stream"}).status_code == 503
        assert c.get("/v1/metrics").status_code == 504


def test_suggest_name_both_paths(client, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/suggest-name", {"name": "Online Shop"})
    for path in ("/v1/generations/suggest-name", "/v1/suggest-name"):
        response = client.post(path, json={"specification": "An online shop"})
        assert response.json() == {"name": "Online Shop"}


# --- evaluation, search, items, models --------------------------------------------------------------


def test_evaluation_routes(client, downstream) -> None:
    downstream.on("GET", f"{EVAL}/v1/metrics", {"metrics": [], "default_heuristics": []})
    downstream.on("POST", f"{EVAL}/v1/evaluate", {"request": {"candidate": "x"}, "results": []})
    downstream.on("POST", f"{EVAL}/v1/evaluate/syntax", {"metric": "syntax"})
    assert client.get("/v1/metrics").json()["metrics"] == []
    assert client.post("/v1/evaluate", json={"candidate": "x"}).json()["results"] == []
    assert client.post("/v1/evaluate/syntax", json={"candidate": "x"}).json() == {"metric": "syntax"}
    assert client.post("/v1/evaluate/nope", json={"candidate": "x"}).status_code == 422
    assert client.post("/v1/evaluate", json={"candidate": ""}).status_code == 422


def test_search_routes(client, downstream) -> None:
    page = {"target": "specifications", "query_type": "text", "mode": "lexical", "hits": [], "total": 0,
            "page": 1, "page_size": 10}
    downstream.on("POST", f"{SEARCH}/v1/search/specifications/from-text", page)
    downstream.on("POST", f"{SEARCH}/v1/search", page)
    downstream.on("GET", f"{SEARCH}/v1/items/se2_exams_1",
                  {"item_id": "se2_exams_1", "dataset": "se2_exams", "title": "t", "specification": "s",
                   "diagrams": []})
    assert client.post("/v1/search/specifications/from-text", json={"query": "shop"}).json() == page
    assert downstream.body() == {"query": "shop"}
    assert client.post("/v1/search/diagrams/from-text", json={"query": "x", "mode": "structural"}).status_code == 422
    assert client.post("/v1/search", json={"query": "shop", "target": "specifications",
                                           "query_type": "text"}).status_code == 200
    assert client.get("/v1/items/se2_exams_1").json()["item_id"] == "se2_exams_1"
    downstream.on("GET", f"{SEARCH}/v1/items/missing", lambda _r: httpx.Response(404, json={"detail": "nope"}))
    assert client.get("/v1/items/missing").status_code == 404
    count = len(downstream.requests)
    for bad in ("%2E%2E", "..%3Fx=1", "a%23b"):  # no path/query injection into the search service URL
        assert client.get(f"/v1/items/{bad}").status_code == 422
    assert len(downstream.requests) == count


def test_models_and_capabilities_are_local(client, downstream) -> None:
    models = client.get("/v1/models").json()
    assert any(m["model"] == "qwen3.5-9b" for m in models)
    assert all(not m["embedding"] for m in client.get("/v1/models", params={"role": "generation"}).json())
    assert all(m["embedding"] for m in client.get("/v1/models", params={"role": "embedding"}).json())
    assert client.get("/v1/capabilities").status_code == 200
    assert downstream.requests == []


# --- rate limits ------------------------------------------------------------------------------------


def test_rate_limits_per_ip_per_user_and_admin_exempt(tmp_path, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/suggest-name", {"name": "n"})
    with make_client(tmp_path, downstream, rate_limit_anonymous="2/minute", rate_limit_user="3/minute") as c:
        alice, bob, admin = make_user(c, "alice"), make_user(c, "bob"), admin_headers(c)
        c.post("/v1/auth/register", json={"username": "pending", "password": "user-password-1"})
        from m5_support import login

        pending = login(c, "pending", "user-password-1")

        def call(headers=None):
            return c.post("/v1/suggest-name", json={"specification": "s"}, headers=headers or {})

        assert [call().status_code for _ in range(2)] == [200, 200]
        blocked = call()
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1
        # Pending users count as anonymous: same IP bucket, already exhausted.
        assert call(pending).status_code == 429
        # Authorized users have their own per-user bucket.
        assert [call(alice).status_code for _ in range(4)] == [200, 200, 200, 429]
        assert call(bob).status_code == 200
        # Admins are exempt.
        assert all(call(admin).status_code == 200 for _ in range(10))
        # Route groups have separate counters.
        downstream.on("POST", f"{EVAL}/v1/evaluate", {"request": {"candidate": "x"}, "results": []})
        assert c.post("/v1/evaluate", json={"candidate": "x"}).status_code == 200
        # Nothing is limited on the data / capability routes.
        assert c.get("/v1/capabilities").status_code == 200


def test_auth_rate_limit(tmp_path) -> None:
    with make_client(tmp_path, rate_limit_auth="3/minute") as c:
        codes = [c.post("/v1/auth/login", json={"username": "x" * 3, "password": "wrong-password"}).status_code
                 for _ in range(4)]
        assert codes == [401, 401, 401, 429]


def test_rate_limiting_can_be_disabled(tmp_path, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/suggest-name", {"name": "n"})
    with make_client(tmp_path, downstream, rate_limit_anonymous="1/minute", rate_limit_enabled=False) as c:
        assert all(c.post("/v1/suggest-name", json={"specification": "s"}).status_code == 200 for _ in range(3))


def test_request_body_size_limit(tmp_path, downstream) -> None:
    downstream.on("POST", f"{GEN}/v1/generate", record())
    with make_client(tmp_path, downstream, max_request_bytes=2000) as c:
        assert c.post("/v1/generate", json=VALID_REQUEST).status_code == 200
        big = {**VALID_REQUEST, "specification": "x" * 3000}
        assert c.post("/v1/generate", json=big).status_code == 413
        chunked = c.post("/v1/generate", content=iter([b'{"specification": "', b"x" * 3000, b'"}']),
                         headers={"content-type": "application/json"})
        assert chunked.status_code == 413
    assert len(downstream.requests) == 1
