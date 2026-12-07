"""M6: gateway persistence of what the services really produce, and session edge cases.

Saved generations / evaluations are built by the real generation and evaluation engines (offline fakes), so a
field added to a record or report that the gateway forgets to store shows up here.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from m3_engine_test import engine as evaluation_engine
from m3_support import DIAGRAM
from m5_support import ADMIN, PASSWORD, admin_headers, login, make_client, make_user
from m6_generation_stream_test import ScriptedClient, make_engine, record_of, request, run
from uml_generator.domains.contracts.evaluation import EvaluationReport, EvaluationRequest, MetricId
from uml_generator.domains.contracts.generation import (
    GenerationRecord,
    OutputStep,
    ToolCallStep,
    ToolResultStep,
)
from uml_generator.gateway.models import AuthSession, utcnow

ITEM = "se2_exams_20200904"
VOLATILE = {"id", "created_at"}


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


@pytest.fixture
def alice(client):
    return make_user(client, "alice")


def gateway(client):
    return client.app.state.gateway


def generated_record(**prompting) -> GenerationRecord:
    prompting = prompting or {"few_shot": {"enabled": True, "k": 2}, "cot": {"enabled": True}}
    return record_of(run(make_engine(ScriptedClient()), request(ITEM, **prompting)))


def with_agentic_trace(record: GenerationRecord) -> GenerationRecord:
    """A record with every trace step type (as an agentic run produces them)."""
    trace = [
        *record.trace,
        ToolCallStep(id="c1", name="syntax_check", arguments={"diagram": DIAGRAM}),
        ToolResultStep(call_id="c1", name="syntax_check", success=True, result={"valid": True, "errors": []}),
        OutputStep(content="intermediate candidate"),
    ]
    return record.model_copy(update={"trace": trace, "best_effort": True})


def save_generation(client, headers, record: GenerationRecord, name: str = "run") -> dict:
    response = client.post("/v1/generations", json={"name": name, "record": record.model_dump(mode="json")},
                           headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def load_generation(client, headers, generation_id: str) -> GenerationRecord:
    response = client.get(f"/v1/generations/{generation_id}", headers=headers)
    assert response.status_code == 200, response.text
    return GenerationRecord.model_validate(response.json())


# --- generations ------------------------------------------------------------------------------------


@pytest.mark.parametrize("prompting", [
    {"few_shot": {"enabled": True, "k": 2}, "cot": {"enabled": True}},
    {"rag": {"enabled": True, "k": 2, "mode": "lexical"}},
    {"few_shot": {"enabled": True, "k": 0}, "format": "text"},  # adjustments + text prompt
], ids=["fs_cot", "rag", "adjusted_text"])
def test_engine_record_round_trips_through_the_gateway(client, alice, prompting) -> None:
    original = with_agentic_trace(generated_record(**prompting))
    summary = save_generation(client, alice, original)
    loaded = load_generation(client, alice, summary["id"])

    exclude = VOLATILE | {"output_rule"}  # output_rule: see the xfail below
    assert loaded.model_dump(mode="json", exclude=exclude) == original.model_dump(mode="json", exclude=exclude)
    assert loaded.id == summary["id"] != original.id
    assert loaded.created_at == original.created_at  # the generation time, not the save time
    assert summary["source_item_id"] == ITEM and summary["model"] == original.config.model.model


@pytest.mark.xfail(strict=True, reason="gateway drops GenerationRecord.output_rule: no column in GenerationRow "
                                       "(gateway/models.py) and not written/read in gateway/data.py "
                                       "save_generation / to_record")
def test_output_rule_of_an_agentic_record_survives_saving(client, alice) -> None:
    original = generated_record().model_copy(update={"output_rule": "final_answer"})
    loaded = load_generation(client, alice, save_generation(client, alice, original)["id"])
    assert loaded.output_rule == "final_answer"


@pytest.mark.xfail(strict=True, reason="names are stripped after the min_length=1 check (GenerationSave / "
                                       "GenerationRename): a whitespace-only name is stored as ''")
@pytest.mark.parametrize("operation", ["save", "rename"])
def test_whitespace_only_names_are_rejected(client, alice, operation) -> None:
    record = generated_record().model_dump(mode="json")
    if operation == "save":
        response = client.post("/v1/generations", json={"name": "   ", "record": record}, headers=alice)
    else:
        gid = save_generation(client, alice, generated_record())["id"]
        response = client.patch(f"/v1/generations/{gid}", json={"name": "   "}, headers=alice)
    assert response.status_code == 422


def test_rename_trims_and_keeps_the_record(client, alice) -> None:
    original = generated_record()
    gid = save_generation(client, alice, original, name="first")["id"]
    renamed = client.patch(f"/v1/generations/{gid}", json={"name": "  Second name "}, headers=alice)
    assert renamed.status_code == 200 and renamed.json()["name"] == "Second name"
    listing = client.get("/v1/generations", headers=alice).json()
    assert [(g["id"], g["name"]) for g in listing] == [(gid, "Second name")]
    loaded = load_generation(client, alice, gid)
    assert loaded.model_dump(mode="json", exclude=VOLATILE) == original.model_dump(mode="json", exclude=VOLATILE)


def test_same_record_saved_twice_gives_two_entries(client, alice) -> None:
    record = generated_record()
    first, second = save_generation(client, alice, record, "a"), save_generation(client, alice, record, "b")
    assert first["id"] != second["id"]
    client.delete(f"/v1/generations/{first['id']}", headers=alice)
    assert load_generation(client, alice, second["id"]).diagram == record.diagram
    assert client.get(f"/v1/generations/{first['id']}", headers=alice).status_code == 404


def test_title_sort_is_case_insensitive(client, alice) -> None:
    record = generated_record()
    for name in ("beta", "Alpha", "gamma"):
        save_generation(client, alice, record, name)
    asc = client.get("/v1/generations", params={"sort": "title", "order": "asc"}, headers=alice).json()
    assert [g["name"] for g in asc] == ["Alpha", "beta", "gamma"]


# --- evaluations ------------------------------------------------------------------------------------


def engine_report(**request) -> EvaluationReport:
    body = {"candidate": DIAGRAM, "source_item_id": ITEM, **request}
    return evaluation_engine(embedding_model="embeddinggemma-2").evaluate(EvaluationRequest.model_validate(body))


@pytest.mark.parametrize("reference", [{"item_id": ITEM}, {"item_id": ITEM, "diagram_id": "v1_base"},
                                       {"text": DIAGRAM}, None], ids=["item", "diagram", "text", "none"])
def test_engine_report_round_trips_through_the_gateway(client, alice, reference) -> None:
    report = engine_report(**({"reference": reference} if reference else {}))
    saved = client.post("/v1/evaluations", json={"report": report.model_dump(mode="json")}, headers=alice)
    assert saved.status_code == 201, saved.text
    loaded = client.get(f"/v1/evaluations/{saved.json()['id']}", headers=alice).json()
    got = EvaluationReport.model_validate(loaded["report"])
    assert got.model_dump(mode="json", exclude=VOLATILE) == report.model_dump(mode="json", exclude=VOLATILE)
    assert got.created_at == report.created_at and got.id == loaded["id"]

    summary = client.get("/v1/evaluations", headers=alice).json()[0]
    assert summary["metrics"] == [r.metric.value for r in report.results]
    assert summary["has_reference_text"] is (reference is not None and "text" in reference)
    assert summary["reference_item_id"] == (reference or {}).get("item_id")
    assert summary["reference_diagram_id"] == (reference or {}).get("diagram_id")
    assert summary["calibration_version"] == report.calibration_version


def test_stale_and_error_results_round_trip(client, alice) -> None:
    stale_engine = evaluation_engine(embedding_model="embeddinggemma-2", dataset_version=lambda: "ds-changed")
    report = stale_engine.evaluate(EvaluationRequest(
        candidate="@startuml\n[A] -> B\n@enduml", specification="spec",
        metrics=[MetricId.EMBEDDING_SPEC, MetricId.HEURISTICS, MetricId.GRAPH_SIMILARITY],
    ))
    statuses = {r.metric.value: (r.status.value, r.calibration_status) for r in report.results}
    assert statuses["heuristics"][0] == "error" and statuses["graph_similarity"][0] == "skipped"
    assert statuses["embedding_spec"][1].value == "stale"
    saved = client.post("/v1/evaluations", json={"report": report.model_dump(mode="json")}, headers=alice).json()
    got = EvaluationReport.model_validate(saved["report"])
    assert got.model_dump(mode="json", exclude=VOLATILE) == report.model_dump(mode="json", exclude=VOLATILE)


def test_evaluation_linked_to_an_engine_generation(client, alice) -> None:
    record = generated_record()
    gid = save_generation(client, alice, record)["id"]
    report = engine_report(candidate=record.diagram, metrics=["syntax"])
    saved = client.post("/v1/evaluations", json={"report": report.model_dump(mode="json"), "generation_id": gid},
                        headers=alice).json()
    assert saved["generation_id"] == gid and saved["report"]["request"]["candidate"] == record.diagram
    other = client.post("/v1/evaluations", json={"report": report.model_dump(mode="json"), "generation_id": "nope"},
                        headers=alice)
    assert other.status_code == 404


# --- feedback ---------------------------------------------------------------------------------------


def test_feedback_snapshot_survives_deleting_its_generation(client, alice) -> None:
    gid = save_generation(client, alice, generated_record())["id"]
    created = client.post("/v1/feedback", json={"target_type": "generation", "target_id": gid, "rating": "up",
                                                "comment": "good"}, headers=alice).json()
    assert created["linked"] is True and created["snapshot"]["diagram"]
    assert client.delete(f"/v1/generations/{gid}", headers=alice).status_code == 204
    after = client.get("/v1/feedback", headers=alice).json()
    assert len(after) == 1 and after[0]["id"] == created["id"]
    assert after[0]["snapshot"] == created["snapshot"] and after[0]["comment"] == "good"
    assert after[0]["target_id"] == gid and after[0]["linked"] is False


def test_feedback_listing_is_newest_first_and_paginated(client, alice) -> None:
    ids = [client.post("/v1/feedback", json={"target_type": "search", "target_id": f"s{i}", "rating": "up",
                                             "snapshot": {"i": i}}, headers=alice).json()["id"] for i in range(3)]
    first = client.get("/v1/feedback", params={"page_size": 2}, headers=alice)
    second = client.get("/v1/feedback", params={"page_size": 2, "page": 2}, headers=alice)
    assert first.headers["x-total-count"] == second.headers["x-total-count"] == "3"
    got = [f["id"] for f in first.json()] + [f["id"] for f in second.json()]
    assert sorted(got) == sorted(ids) and len(set(got)) == 3
    assert [f["target_id"] for f in first.json() + second.json()] == ["s2", "s1", "s0"]


# --- sessions ---------------------------------------------------------------------------------------


def me(client, headers=None) -> dict:
    return client.get("/v1/auth/me", headers=headers or {}).json()


def test_username_is_case_insensitive_at_login(client) -> None:
    response = client.post("/v1/auth/login", json={"username": ADMIN[0].upper(), "password": ADMIN[1]})
    assert response.status_code == 200 and response.json()["user"]["username"] == ADMIN[0]


def test_login_and_me_report_the_same_future_expiry(client) -> None:
    response = client.post("/v1/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]}).json()
    expires = datetime.fromisoformat(response["expires_at"])
    now = datetime.now(timezone.utc)
    ttl = timedelta(hours=gateway(client).settings.session_ttl_hours)
    assert now + ttl - timedelta(minutes=1) < expires <= now + ttl + timedelta(minutes=1)
    info = me(client, {"Authorization": f"Bearer {response['token']}"})
    assert datetime.fromisoformat(info["expires_at"]) == expires and info["can_save"] is True


def test_bearer_header_wins_over_the_cookie(client) -> None:
    token = admin_headers(client)["Authorization"].split()[1]
    client.cookies.set("compogen_session", token)
    try:
        assert me(client)["user"]["username"] == ADMIN[0]
        assert me(client, {"Authorization": "Bearer stale-token"})["user"] is None
        # a non-bearer Authorization header is ignored: the cookie is used
        assert me(client, {"Authorization": "Basic YWRtaW46YWRtaW4="})["user"]["username"] == ADMIN[0]
    finally:
        client.cookies.clear()


def test_sessions_are_independent(client) -> None:
    first, second = admin_headers(client), admin_headers(client)
    assert first != second
    assert client.post("/v1/auth/logout", headers=first).status_code == 204
    assert me(client, first)["user"] is None and me(client, second)["user"]["username"] == ADMIN[0]


def test_sliding_expiry_extends_an_idle_session(client) -> None:
    headers = admin_headers(client)
    soon = utcnow() + timedelta(minutes=5)
    with gateway(client).session() as db:
        for session in db.scalars(select(AuthSession)):
            session.last_seen_at = utcnow() - timedelta(minutes=2)
            session.expires_at = soon
    info = me(client, headers)
    assert info["user"]["username"] == ADMIN[0]
    assert datetime.fromisoformat(info["expires_at"]) > soon + timedelta(hours=1)


def test_authorizing_a_pending_user_takes_effect_on_the_live_session(client) -> None:
    created = client.post("/v1/auth/register", json={"username": "carol", "password": PASSWORD}).json()
    headers = login(client, "carol", PASSWORD)
    assert me(client, headers)["can_save"] is False
    assert client.get("/v1/generations", headers=headers).status_code == 403
    client.patch(f"/v1/admin/users/{created['id']}", json={"is_authorized": True}, headers=admin_headers(client))
    assert me(client, headers)["can_save"] is True
    assert client.get("/v1/generations", headers=headers).status_code == 200


def test_deleted_users_tokens_become_anonymous(client) -> None:
    headers = make_user(client, "dave")
    uid = me(client, headers)["user"]["id"]
    assert client.delete(f"/v1/admin/users/{uid}", headers=admin_headers(client)).status_code == 204
    assert me(client, headers) == {"user": None, "can_save": False, "expires_at": None}
    assert client.get("/v1/generations", headers=headers).status_code == 401


def test_rotating_the_session_secret_ends_existing_sessions(tmp_path) -> None:
    with make_client(tmp_path, session_secret="secret-one-0123456789") as first:
        headers = admin_headers(first)
        assert me(first, headers)["user"]["username"] == ADMIN[0]
    with make_client(tmp_path, session_secret="secret-two-0123456789") as second:
        assert me(second, headers)["user"] is None
        assert me(second, admin_headers(second))["user"]["username"] == ADMIN[0]


def test_saved_data_is_unaffected_by_a_new_login(client, alice) -> None:
    gid = save_generation(client, alice, generated_record())["id"]
    again = login(client, "alice", PASSWORD)
    assert load_generation(client, again, gid).id == gid
