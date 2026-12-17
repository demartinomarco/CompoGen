"""Shared helpers of the M5 gateway tests (not a test module)."""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from typing import Any

import httpx
from fastapi.testclient import TestClient

from uml_generator.gateway.config import GatewaySettings
from uml_generator.services.api.app import create_app

ADMIN = ("admin", "admin-password-1")
PASSWORD = "user-password-1"

VALID_REQUEST: dict[str, Any] = {
    "specification": "An online shop with a catalog, a cart and a payment gateway.",
    "model": {"host": "llamacpp", "model": "qwen3.5-9b"},
}


def record(spec: str = "An online shop.", diagram: str = "@startuml\n[Shop] -- Order_I\n@enduml",
           **extra: Any) -> dict[str, Any]:
    return {
        "id": "rec-1",
        "created_at": "2026-11-20T10:00:00Z",
        "config": {**VALID_REQUEST, "specification": spec, "source_item_id": "se2_exams_20200904",
                   "exclude_item_ids": ["se2_exams_20200904"]},
        "rendered_prompt": {"format": "chat", "messages": [{"role": "user", "content": spec}]},
        "examples": [{"item_id": "se2_exams_20210113", "diagram_id": "v0_base", "score": 0.7,
                      "selector": "lexical", "role": "few_shot", "rank": 1}],
        "excluded_item_ids": ["se2_exams_20200904"],
        "trace": [{"type": "thinking", "content": "hmm"},
                  {"type": "tool_call", "id": "c1", "name": "syntax_check", "arguments": {"x": 1}}],
        "diagram": diagram,
        "generation_info": {"endpoint": "http://llm", "model": "qwen3.5-9b"},
        "timings": {"total_ms": 1234},
        "token_usage": {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30},
        "code_version": "abc123",
        "template_hashes": {"chat.jsonl.jinja": "deadbeef"},
        "index_version": "specs-v1",
        **extra,
    }


def report(candidate: str = "@startuml\n[A] -- B_I\n@enduml") -> dict[str, Any]:
    return {
        "request": {"candidate": candidate, "specification": "spec",
                    "reference": {"item_id": "se2_exams_20200904", "diagram_id": "v1_base"}},
        "results": [{"metric": "syntax", "family": "syntactic", "mode": "intrinsic", "raw_value": 1.0,
                     "decision": True}],
        "calibration_version": "icsa2027",
    }


class Downstream:
    """A fake of the three compute services behind an ``httpx.MockTransport``; records the requests."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.handlers: dict[tuple[str, str], Callable[[httpx.Request], httpx.Response]] = {}

    def on(self, method: str, url: str, handler: Callable[[httpx.Request], httpx.Response] | dict | list) -> None:
        if not callable(handler):
            payload = handler
            handler = lambda _req: httpx.Response(200, json=payload)  # noqa: E731
        self.handlers[(method, url)] = handler

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = (request.method, f"{request.url.scheme}://{request.url.host}:{request.url.port}{request.url.path}")
        handler = self.handlers.get(key)
        if handler is None:
            return httpx.Response(404, json={"detail": f"no fake for {key}"})
        return handler(request)

    def body(self, index: int = -1) -> Any:
        return json.loads(self.requests[index].content)


GEN = "http://gen:8001"
EVAL = "http://eval:8002"
SEARCH = "http://search:8003"


def make_settings(tmp_path: Any, **overrides: Any) -> GatewaySettings:
    base = GatewaySettings(
        database_url=f"sqlite:///{tmp_path / 'gateway.sqlite3'}",
        admin_username=ADMIN[0], admin_password=ADMIN[1],
        rate_limit_anonymous="1000/minute", rate_limit_user="1000/minute", rate_limit_auth="1000/minute",
        generation_url=GEN, evaluation_url=EVAL, search_url=SEARCH,
    )
    return dataclasses.replace(base, **overrides)


def make_client(tmp_path: Any, downstream: Downstream | None = None, **overrides: Any) -> TestClient:
    transport = httpx.MockTransport(downstream or Downstream())
    return TestClient(create_app(make_settings(tmp_path, **overrides), transport=transport))


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def admin_headers(client: TestClient) -> dict[str, str]:
    return login(client, *ADMIN)


def make_user(client: TestClient, username: str, *, authorize: bool = True, admin: bool = False) -> dict[str, str]:
    response = client.post("/v1/auth/register", json={"username": username, "password": PASSWORD})
    assert response.status_code == 201, response.text
    if authorize or admin:
        update = {"is_authorized": True} if not admin else {"is_admin": True}
        r = client.patch(f"/v1/admin/users/{response.json()['id']}", json=update, headers=admin_headers(client))
        assert r.status_code == 200, r.text
    return login(client, username, PASSWORD)
