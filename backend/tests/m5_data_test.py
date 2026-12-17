"""M5 gateway: saved generations / evaluations / feedback (CRUD, sorting, pagination, owner scoping)."""
from __future__ import annotations

import time

import pytest

from m5_support import make_client, make_user, record, report


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


@pytest.fixture
def alice(client):
    return make_user(client, "alice")


@pytest.fixture
def bob(client):
    return make_user(client, "bob")


def save(client, headers, name: str, **kwargs) -> dict:
    response = client.post("/v1/generations", json={"name": name, "record": record(**kwargs)}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_save_and_get_generation_round_trips_the_record(client, alice) -> None:
    summary = save(client, alice, "  My shop  ")
    assert summary["name"] == "My shop" and summary["model"] == "qwen3.5-9b"
    assert summary["source_item_id"] == "se2_exams_20200904"
    full = client.get(f"/v1/generations/{summary['id']}", headers=alice).json()
    from uml_generator.domains.contracts.generation import GenerationRecord

    expected = GenerationRecord.model_validate(record()).model_dump(mode="json", exclude={"id", "created_at"})
    actual = GenerationRecord.model_validate(full).model_dump(mode="json", exclude={"id", "created_at"})
    assert actual == expected
    assert full["id"] == summary["id"]
    assert full["created_at"].startswith("2026-11-20T10:00:00")


def test_model_capability_snapshot_is_stored(client, alice) -> None:
    from uml_generator.gateway.models import GenerationRow

    summary = save(client, alice, "x")
    with client.app.state.gateway.session() as db:
        row = db.get(GenerationRow, summary["id"])
        assert row.model_snapshot and row.model_snapshot["model"] == "qwen3.5-9b"
        assert row.resolved_config["model"]["model"] == "qwen3.5-9b"


def test_save_requires_a_record(client, alice) -> None:
    response = client.post("/v1/generations", json={"name": "x", "record_id": "abc"}, headers=alice)
    assert response.status_code == 422


def test_list_sorting_and_pagination(client, alice) -> None:
    for name in ("banana", "Apple", "cherry"):
        save(client, alice, name)
        time.sleep(0.01)
    by_date = client.get("/v1/generations", headers=alice)
    assert by_date.headers["x-total-count"] == "3"
    assert [g["name"] for g in by_date.json()] == ["cherry", "Apple", "banana"]
    by_title = client.get("/v1/generations", params={"sort": "title", "order": "asc"}, headers=alice).json()
    assert [g["name"] for g in by_title] == ["Apple", "banana", "cherry"]
    page = client.get("/v1/generations", params={"sort": "title", "order": "asc", "page": 2, "page_size": 2},
                      headers=alice).json()
    assert [g["name"] for g in page] == ["cherry"]
    assert client.get("/v1/generations", params={"sort": "size"}, headers=alice).status_code == 422


def test_rename_and_delete(client, alice) -> None:
    gid = save(client, alice, "old")["id"]
    assert client.patch(f"/v1/generations/{gid}", json={"name": "new"}, headers=alice).json()["name"] == "new"
    assert client.delete(f"/v1/generations/{gid}", headers=alice).status_code == 204
    assert client.get(f"/v1/generations/{gid}", headers=alice).status_code == 404


def test_generations_are_owner_scoped(client, alice, bob) -> None:
    gid = save(client, alice, "mine")["id"]
    assert client.get("/v1/generations", headers=bob).json() == []
    assert client.get(f"/v1/generations/{gid}", headers=bob).status_code == 404
    assert client.patch(f"/v1/generations/{gid}", json={"name": "x"}, headers=bob).status_code == 404
    assert client.delete(f"/v1/generations/{gid}", headers=bob).status_code == 404
    assert client.get(f"/v1/generations/{gid}", headers=alice).status_code == 200


def test_evaluations_standalone_and_linked(client, alice, bob) -> None:
    standalone = client.post("/v1/evaluations", json={"report": report()}, headers=alice)
    assert standalone.status_code == 201
    saved = standalone.json()
    assert saved["generation_id"] is None and saved["report"]["id"] == saved["id"]
    assert saved["report"]["request"]["reference"]["diagram_id"] == "v1_base"

    gid = save(client, alice, "g")["id"]
    linked = client.post("/v1/evaluations", json={"report": report(), "generation_id": gid}, headers=alice).json()
    assert linked["generation_id"] == gid
    listing = client.get("/v1/evaluations", params={"generation_id": gid}, headers=alice)
    assert listing.headers["x-total-count"] == "1"
    assert listing.json()[0]["metrics"] == ["syntax"] and listing.json()[0]["reference_item_id"] == "se2_exams_20200904"
    assert len(client.get("/v1/evaluations", headers=alice).json()) == 2

    # Linking to someone else's generation is refused; reading someone else's evaluation is 404.
    assert client.post("/v1/evaluations", json={"report": report(), "generation_id": gid},
                       headers=bob).status_code == 404
    assert client.get(f"/v1/evaluations/{saved['id']}", headers=bob).status_code == 404
    assert client.delete(f"/v1/evaluations/{saved['id']}", headers=bob).status_code == 404

    # Deleting the generation keeps the evaluation, unlinked.
    client.delete(f"/v1/generations/{gid}", headers=alice)
    assert client.get(f"/v1/evaluations/{linked['id']}", headers=alice).json()["generation_id"] is None
    assert client.delete(f"/v1/evaluations/{saved['id']}", headers=alice).status_code == 204


def test_feedback_on_saved_and_unsaved_targets(client, alice, bob) -> None:
    gid = save(client, alice, "g")["id"]
    linked = client.post("/v1/feedback", json={"target_type": "generation", "target_id": gid, "rating": "up",
                                               "comment": "nice"}, headers=alice)
    assert linked.status_code == 201
    assert linked.json()["linked"] is True
    assert linked.json()["snapshot"]["resolved_config"]["model"]["model"] == "qwen3.5-9b"

    # Someone else's id is treated as unsaved: needs a snapshot.
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": gid, "rating": "down"},
                       headers=bob).status_code == 404
    unsaved = client.post("/v1/feedback", json={"target_type": "evaluation", "target_id": "tmp-1", "rating": "down",
                                                "snapshot": {"metrics": ["syntax"]}}, headers=bob)
    assert unsaved.status_code == 201 and unsaved.json()["linked"] is False

    eid = client.post("/v1/evaluations", json={"report": report()}, headers=alice).json()["id"]
    ev = client.post("/v1/feedback", json={"target_type": "evaluation", "target_id": eid, "rating": "up"},
                     headers=alice).json()
    assert ev["linked"] and ev["snapshot"]["calibration_version"] == "icsa2027"

    assert client.get("/v1/feedback", headers=alice).headers["x-total-count"] == "2"
    assert len(client.get("/v1/feedback", headers=bob).json()) == 1
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": gid, "rating": 5},
                       headers=alice).status_code == 422


def test_feedback_delete_undoes_a_like(client, alice, bob) -> None:
    gid = save(client, alice, "g")["id"]
    bid = save(client, bob, "g")["id"]
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": gid, "rating": "up"},
                       headers=alice).status_code == 201
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": bid, "rating": "up"},
                       headers=bob).status_code == 201
    # Re-clicking the active thumb deletes the row (the undo) — one user's row only.
    ok = client.request("DELETE", "/v1/feedback",
                        params={"target_type": "generation", "target_id": gid}, headers=alice)
    assert ok.status_code == 204
    assert client.get("/v1/feedback", headers=alice).headers["x-total-count"] == "0"
    assert len(client.get("/v1/feedback", headers=bob).json()) == 1
    # Idempotent: deleting a row that is already gone still succeeds.
    assert client.request("DELETE", "/v1/feedback",
                          params={"target_type": "generation", "target_id": gid},
                          headers=alice).status_code == 204


def test_search_feedback_needs_snapshot_and_is_never_linked(client, alice) -> None:
    snap = {"query": "order", "mode": "hybrid", "hits": [{"id": "d1", "score": 0.9}]}
    ok = client.post("/v1/feedback", json={"target_type": "search", "target_id": "s-1", "rating": "up",
                                           "snapshot": snap}, headers=alice)
    assert ok.status_code == 201 and ok.json()["linked"] is False and ok.json()["snapshot"] == snap
    bad = client.post("/v1/feedback", json={"target_type": "search", "target_id": "s-2", "rating": "up"},
                      headers=alice)
    assert bad.status_code == 404


def test_feedback_for_the_same_target_updates_one_row(client, alice) -> None:
    # Re-sending feedback (e.g. after a reload, or switching up -> down) must not pile up duplicates.
    first = client.post("/v1/feedback", json={"target_type": "search", "target_id": "s-1", "rating": "up",
                                              "snapshot": {"query": "shop"}}, headers=alice)
    second = client.post("/v1/feedback", json={"target_type": "search", "target_id": "s-1", "rating": "down",
                                               "snapshot": {"query": "shop"}}, headers=alice)
    assert first.status_code == second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    listing = client.get("/v1/feedback", headers=alice).json()
    assert len(listing) == 1 and listing[0]["rating"] == "down"
    # Another user's feedback on the same target id is independent.
    bob_row = client.post("/v1/feedback", json={"target_type": "search", "target_id": "s-1", "rating": "up",
                                                "snapshot": {"query": "shop"}},
                          headers=make_user(client, "carol-fb"))
    assert bob_row.status_code == 201
    assert len(client.get("/v1/feedback", headers=alice).json()) == 1


def test_liking_before_saving_links_the_feedback_to_the_saved_generation(client, alice) -> None:
    # The UI likes the unsaved record by its record id, then saves it under a fresh row id: the feedback
    # must follow the record into the saved row instead of staying orphaned ("unsaved" forever).
    liked = client.post("/v1/feedback", json={"target_type": "generation", "target_id": "rec-1", "rating": "up",
                                              "snapshot": {"diagram": "x"}}, headers=alice)
    assert liked.status_code == 201 and liked.json()["linked"] is False
    gid = save(client, alice, "liked")["id"]
    rows = client.get("/v1/feedback", headers=alice).json()
    assert len(rows) == 1
    assert rows[0]["id"] == liked.json()["id"]
    assert rows[0]["target_id"] == gid and rows[0]["linked"] is True
    assert rows[0]["snapshot"]["diagram"]  # refreshed from the saved record
    # A later like with the saved id updates that same row.
    again = client.post("/v1/feedback", json={"target_type": "generation", "target_id": gid, "rating": "down"},
                        headers=alice)
    assert again.status_code == 201 and again.json()["id"] == liked.json()["id"]
    assert len(client.get("/v1/feedback", headers=alice).json()) == 1


def test_liking_before_saving_links_the_feedback_to_the_saved_evaluation(client, alice) -> None:
    liked = client.post("/v1/feedback", json={"target_type": "evaluation", "target_id": "e-rep-1", "rating": "up",
                                              "snapshot": {"config": {}}}, headers=alice)
    assert liked.status_code == 201 and liked.json()["linked"] is False
    saved = client.post("/v1/evaluations", json={"report": {"id": "e-rep-1", **report()}}, headers=alice)
    assert saved.status_code == 201, saved.text
    rows = client.get("/v1/feedback", headers=alice).json()
    assert len(rows) == 1
    assert rows[0]["target_id"] == saved.json()["id"] and rows[0]["linked"] is True


def test_admin_feedback_export_and_datasets(client, alice) -> None:
    from m5_support import admin_headers

    client.post("/v1/feedback", json={"target_type": "generation", "target_id": "x", "rating": "up",
                                      "snapshot": {}}, headers=alice)
    assert len(client.get("/v1/admin/feedback", headers=admin_headers(client)).json()) == 1
    assert client.get("/v1/datasets").json() == []  # not seeded in this database


def test_admin_feedback_export_target_type_filter(client, alice) -> None:
    from m5_support import admin_headers

    admin = admin_headers(client)
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": "g-1", "rating": "up",
                                             "snapshot": {}}, headers=alice).status_code == 201
    assert client.post("/v1/feedback", json={"target_type": "search", "target_id": "s-1", "rating": "down",
                                             "snapshot": {"query": "shop"}}, headers=alice).status_code == 201
    # Default: every row, whatever the target type.
    assert len(client.get("/v1/admin/feedback", headers=admin).json()) == 2
    # The filter narrows the export to one target type; X-Total-Count follows.
    response = client.get("/v1/admin/feedback", params={"target_type": "search"}, headers=admin)
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1 and rows[0]["target_type"] == "search"
    assert response.headers["X-Total-Count"] == "1"
    # An unknown target type fails validation rather than silently returning everything.
    assert client.get("/v1/admin/feedback", params={"target_type": "bogus"},
                      headers=admin).status_code == 422


def test_admin_generations_union_saved_and_rated_unsaved(client, alice, bob) -> None:
    from m5_support import admin_headers

    admin = admin_headers(client)
    # alice saves one generation and rates it; bob saves one and rates it negatively;
    # alice also rates an unsaved target (snapshot only) -> three admin rows.
    a_saved = save(client, alice, "Alice's shop")
    b_saved = save(client, bob, "Bob's shop")
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": a_saved["id"],
                                             "rating": "up"}, headers=alice).status_code == 201
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": b_saved["id"],
                                             "rating": "down"}, headers=bob).status_code == 201
    assert client.post("/v1/feedback", json={"target_type": "generation", "target_id": "never-saved",
                                             "rating": "up",
                                             "snapshot": {"config": {"specification": "x"},
                                                          "diagram": "@startuml\n@enduml"}},
                       headers=alice).status_code == 201

    response = client.get("/v1/admin/generations", headers=admin)
    assert response.status_code == 200
    rows = response.json()
    assert response.headers["X-Total-Count"] == "3"
    by_id = {r["id"]: r for r in rows}
    assert by_id[a_saved["id"]]["source"] == "saved"
    assert by_id[a_saved["id"]]["username"] == "alice"
    assert by_id[a_saved["id"]]["rating"] == "up"
    assert by_id[b_saved["id"]]["rating"] == "down"
    assert by_id[b_saved["id"]]["username"] == "bob"
    unsaved = [r for r in rows if r["source"] == "feedback"]
    assert len(unsaved) == 1
    assert unsaved[0]["username"] == "alice" and unsaved[0]["rating"] == "up"
    assert unsaved[0]["snapshot"]["config"]["specification"] == "x"
    # Saved rows carry no snapshot (the full record endpoint serves them).
    assert by_id[a_saved["id"]]["snapshot"] is None


def test_admin_generations_saved_without_feedback_is_unmarked(client, alice) -> None:
    from m5_support import admin_headers

    saved = save(client, alice, "No feedback")
    rows = client.get("/v1/admin/generations", headers=admin_headers(client)).json()
    row = next(r for r in rows if r["id"] == saved["id"])
    assert row["rating"] is None  # both thumbs stay neutral


def test_admin_generations_pagination_and_scoping(client, alice, bob) -> None:
    from m5_support import admin_headers

    for i in range(3):
        save(client, alice, f"g{i}")
    admin = admin_headers(client)
    page1 = client.get("/v1/admin/generations?page=1&page_size=2", headers=admin)
    page2 = client.get("/v1/admin/generations?page=2&page_size=2", headers=admin)
    assert page1.headers["X-Total-Count"] == "3"
    assert len(page1.json()) == 2 and len(page2.json()) == 1
    ids = {r["id"] for r in page1.json() + page2.json()}
    assert len(ids) == 3
    # Non-admins are forbidden; anonymous users get 401.
    assert client.get("/v1/admin/generations", headers=alice).status_code == 403
    assert client.get("/v1/admin/generations", headers=bob).status_code == 403
    assert client.get("/v1/admin/generations").status_code == 401


def test_admin_generation_get_reopens_any_user_record(client, alice, bob) -> None:
    from m5_support import admin_headers

    saved = save(client, bob, "Bob's secret shop")  # another user's generation
    admin = admin_headers(client)
    full = client.get(f"/v1/admin/generations/{saved['id']}", headers=admin)
    assert full.status_code == 200
    from uml_generator.domains.contracts.generation import GenerationRecord

    expected = GenerationRecord.model_validate(record()).model_dump(mode="json", exclude={"id", "created_at"})
    actual = GenerationRecord.model_validate(full.json()).model_dump(mode="json", exclude={"id", "created_at"})
    assert actual == expected
    # The owner-scoped route stays scoped: bob cannot see alice's, and vice versa.
    assert client.get(f"/v1/generations/{saved['id']}", headers=alice).status_code == 404
    assert client.get("/v1/admin/generations/missing", headers=admin).status_code == 404
    assert client.get(f"/v1/admin/generations/{saved['id']}", headers=alice).status_code == 403


def save_evaluation(client, headers, report_id: str, **extra) -> dict:
    response = client.post("/v1/evaluations", json={"report": {"id": report_id, **report(**extra)}},
                           headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_admin_evaluations_union_saved_and_rated_unsaved(client, alice, bob) -> None:
    from m5_support import admin_headers, report

    admin = admin_headers(client)
    # An evaluation with reference text, rated by its owner; one saved without feedback;
    # and one rated but never saved (the snapshot is the full report).
    with_text = {**report(), "request": {**report()["request"], "reference": {"text": "the reference"}}}
    rated = client.post("/v1/evaluations", json={"report": {"id": "e-rated", **with_text}}, headers=alice)
    assert rated.status_code == 201, rated.text
    rated_id = rated.json()["id"]
    assert client.post("/v1/feedback", json={"target_type": "evaluation", "target_id": rated_id,
                                             "rating": "up"}, headers=alice).status_code == 201
    unrated = save_evaluation(client, bob, "e-unrated")
    ghost = client.post("/v1/feedback", json={"target_type": "evaluation", "target_id": "e-ghost",
                                              "rating": "down",
                                              "snapshot": {"id": "e-ghost", **report()}}, headers=alice)
    assert ghost.status_code == 201

    response = client.get("/v1/admin/evaluations", headers=admin)
    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "3"
    by_id = {r["id"]: r for r in response.json()}
    assert by_id[rated_id]["source"] == "saved"
    assert by_id[rated_id]["username"] == "alice"
    assert by_id[rated_id]["rating"] == "up"
    assert by_id[rated_id]["metrics"] == ["syntax"]
    assert by_id[rated_id]["has_reference_text"] is True
    assert by_id[rated_id]["calibration_version"] == "icsa2027"
    assert by_id[unrated["id"]]["rating"] is None  # saved without feedback: no mark
    assert "e-ghost" not in by_id  # unsaved rows are keyed by the feedback row id, not the target
    unsaved = [r for r in response.json() if r["source"] == "feedback"]
    assert len(unsaved) == 1
    assert unsaved[0]["username"] == "alice" and unsaved[0]["rating"] == "down"
    assert unsaved[0]["metrics"] == ["syntax"]
    assert unsaved[0]["has_reference_text"] is False  # report() has no reference text
    assert unsaved[0]["snapshot"]["request"]["candidate"]  # the full report rides along
    # Saved rows carry no snapshot (the full-report endpoint serves them).
    assert by_id[rated_id]["snapshot"] is None


def test_admin_evaluations_access_and_get(client, alice) -> None:
    from m5_support import admin_headers

    saved = save_evaluation(client, alice, "e-open")
    admin = admin_headers(client)
    assert client.get("/v1/admin/evaluations", headers=alice).status_code == 403
    assert client.get("/v1/admin/evaluations").status_code == 401
    full = client.get(f"/v1/admin/evaluations/{saved['id']}", headers=admin)
    assert full.status_code == 200
    assert full.json()["report"]["request"]["candidate"]
    assert full.json()["id"] == saved["id"]
    assert client.get("/v1/admin/evaluations/missing", headers=admin).status_code == 404
    page = client.get("/v1/admin/evaluations?page=1&page_size=1", headers=admin)
    assert page.headers["X-Total-Count"] == "1" and len(page.json()) == 1
