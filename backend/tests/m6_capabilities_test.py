"""M6: ``GET /v1/capabilities`` as the UI consumes it (rules, limits, defaults, search modes, agent lists).

Assertions are derived from the backend's own definitions (``RULES``, ``Limits``, the request schema), so the
rule set itself can evolve; what is pinned is that the endpoint and the definitions stay consistent.
"""
from __future__ import annotations

import types
import typing
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from m5_support import VALID_REQUEST, make_client
from uml_generator.domains.capabilities import ModelRole, get_catalog, user_facing
from uml_generator.domains.constraints import RULES, Limits, capabilities_response
from uml_generator.domains.contracts.agent import AGENT_TOOL_IDS
from uml_generator.domains.contracts.evaluation import MetricId
from uml_generator.domains.contracts.generation import GenerationRequest
from uml_generator.domains.contracts.search import SEARCH_MODES


@pytest.fixture
def body(tmp_path) -> dict[str, Any]:
    with make_client(tmp_path) as client:
        response = client.get("/v1/capabilities")
    assert response.status_code == 200, response.text
    return response.json()


def test_endpoint_serves_the_backend_definition(body) -> None:
    # The endpoint serves the user-facing catalog (hidden models removed, C23); the shipped overlay
    # hides nothing, so this equals the full catalog today.
    assert body == capabilities_response(user_facing(get_catalog())).model_dump(mode="json")


# --- rules ----------------------------------------------------------------------------------------------


def test_rules_are_exactly_the_backend_rules_in_order(body) -> None:
    assert [r["id"] for r in body["rules"]] == [r.id for r in RULES]
    assert body["rules"] == [r.model_dump(mode="json") for r in RULES]
    assert len({r["id"] for r in body["rules"]}) == len(body["rules"])


def test_every_rule_is_described_and_typed(body) -> None:
    for rule in body["rules"]:
        assert rule["kind"] in {"violation", "coercion", "schema"}, rule
        assert rule["description"].strip() and rule["fields"], rule


def _field_type(model: type[BaseModel], name: str) -> Any:
    annotation = model.model_fields[name].annotation
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        models = [a for a in typing.get_args(annotation) if isinstance(a, type) and issubclass(a, BaseModel)]
        return models[0] if models else annotation
    return annotation


def resolves(path: str) -> bool:
    model: Any = GenerationRequest
    for part in path.split("."):
        if not (isinstance(model, type) and issubclass(model, BaseModel)) or part not in model.model_fields:
            return False
        model = _field_type(model, part)
    return True


def test_rule_fields_are_real_request_fields(body) -> None:
    """The UI maps rules to form controls by these dotted paths."""
    assert resolves("prompting.few_shot.k") and not resolves("prompting.few_shot.nope")
    missing = {(r["id"], f) for r in body["rules"] for f in r["fields"] if not resolves(f)}
    assert missing == set()


# --- limits ----------------------------------------------------------------------------------------------


def test_limits_match_the_contract_constants(body) -> None:
    assert body["limits"] == Limits().model_dump(mode="json")
    assert body["limits"]["few_shot_k_min"] <= body["limits"]["few_shot_k_max"]
    assert body["limits"]["rag_k_min"] <= body["limits"]["rag_k_max"]


def _request(path: str, value: int) -> GenerationRequest:
    payload: dict[str, Any] = {**VALID_REQUEST}
    node = payload
    parts = path.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value
    return GenerationRequest.model_validate(payload)


@pytest.mark.parametrize(("path", "low", "high"), [
    ("prompting.few_shot.k", "few_shot_k_min", "few_shot_k_max"),
    ("prompting.rag.k", "rag_k_min", "rag_k_max"),
    ("agentic.max_iterations", None, "agentic_max_iterations_max"),
])
def test_limits_are_the_bounds_the_request_schema_enforces(body, path, low, high) -> None:
    limits = body["limits"]
    minimum = limits[low] if low else 1
    maximum = limits[high]
    assert _request(path, minimum) and _request(path, maximum)
    for outside in (minimum - 1, maximum + 1):
        with pytest.raises(ValidationError):
            _request(path, outside)


def test_schema_rules_name_the_bounded_fields(body) -> None:
    schema_fields = {f for r in body["rules"] if r["kind"] == "schema" for f in r["fields"]}
    assert {"prompting.few_shot.k", "prompting.rag.k", "agentic.max_iterations"} <= schema_fields


# --- defaults and models ------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["generation", "judge", "embedding"])
def test_defaults_point_at_catalog_models_of_the_right_kind(body, role) -> None:
    default = body["defaults"][role]
    catalog = get_catalog()
    assert default == catalog.default(ModelRole(role)).model_dump(mode="json")
    assert default["role"] == role
    if default["model"] is None:
        return
    listed = [m for m in body["models"] if m["model"] == default["model"]]
    assert listed, f"default {role} model {default['model']!r} is not in the catalog"
    if role == "embedding":
        assert any(m["embedding"] for m in listed)
    else:
        assert any(not m["embedding"] for m in listed)


def test_offline_defaults_are_the_documented_ones(body) -> None:
    assert body["defaults"]["generation"]["model"] == "qwen3.5-9b"
    assert body["defaults"]["embedding"]["model"] == "embeddinggemma-2"
    assert body["catalog_status"]["source"] == "overlay"


def test_models_match_the_models_endpoint(tmp_path, body) -> None:
    with make_client(tmp_path) as client:
        models = client.get("/v1/models").json()
    assert body["models"] == models


# --- search modes and agent lists -----------------------------------------------------------------------


def test_search_modes_cover_every_combination_with_its_default(body) -> None:
    served = {(r["target"], r["query_type"]): r for r in body["search_modes"]}
    assert set(served) == {(t.value, q.value) for t, q in SEARCH_MODES}
    for (target, query_type), modes in SEARCH_MODES.items():
        rule = served[(target.value, query_type.value)]
        assert rule["modes"] == [m.value for m in modes] and rule["default"] == modes[0].value


def test_agent_tools_and_metrics_are_known_ids(body) -> None:
    assert [t["id"] for t in body["agent_tools"]] == list(AGENT_TOOL_IDS)
    assert {m["id"] for m in body["agent_metrics"]} <= {m.value for m in MetricId}
