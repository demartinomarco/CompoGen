"""M5 gateway: auth flows, sessions, the authorization matrix and the admin safety rules."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from m5_support import ADMIN, PASSWORD, admin_headers, login, make_client, make_user, record
from uml_generator.gateway.models import AuthSession, User, utcnow


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


def gateway(client):
    return client.app.state.gateway


def user_id(client, headers) -> str:
    return client.get("/v1/auth/me", headers=headers).json()["user"]["id"]


# --- default admin, registration, login -------------------------------------------------------------


def test_default_admin_is_created_from_settings(client) -> None:
    info = client.get("/v1/auth/me", headers=admin_headers(client)).json()
    assert info["user"]["username"] == "admin"
    assert info["user"]["is_admin"] and info["user"]["is_authorized"] and info["can_save"]
    assert info["expires_at"]


def test_default_admin_not_recreated_and_not_needed_without_settings(tmp_path) -> None:
    with make_client(tmp_path, admin_username=None, admin_password=None) as c:
        assert c.post("/v1/auth/login", json={"username": "admin", "password": ADMIN[1]}).status_code == 401
    with make_client(tmp_path) as c:  # same database: the admin now gets created once
        admin_headers(c)
        with gateway(c).session() as db:
            assert len(db.scalars(select(User).where(User.is_admin)).all()) == 1


def test_default_admin_takes_over_a_preregistered_name_with_the_env_password(tmp_path) -> None:
    # Someone registers the future admin name while no admin is configured ...
    with make_client(tmp_path, admin_username=None, admin_password=None) as c:
        assert c.post("/v1/auth/register", json={"username": "admin", "password": "squatter-pw"}).status_code == 201
        squatter = login(c, "admin", "squatter-pw")
    # ... then the operator sets ADMIN_USERNAME=admin: the squatter's password and session stop working.
    with make_client(tmp_path) as c:
        assert c.get("/v1/auth/me", headers=squatter).json()["user"] is None
        assert c.post("/v1/auth/login", json={"username": "admin", "password": "squatter-pw"}).status_code == 401
        assert c.get("/v1/auth/me", headers=admin_headers(c)).json()["user"]["is_admin"]


def test_default_admin_needs_a_long_enough_password(tmp_path) -> None:
    with make_client(tmp_path, admin_password="short") as c:
        with gateway(c).session() as db:
            assert db.scalars(select(User)).all() == []
    with make_client(tmp_path, admin_password="change-me") as c:  # the .env.example placeholder
        with gateway(c).session() as db:
            assert db.scalars(select(User)).all() == []


def test_password_hash_is_argon2_and_token_is_hashed(client) -> None:
    headers = admin_headers(client)
    token = headers["Authorization"].split()[1]
    with gateway(client).session() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user.password_hash.startswith("$argon2id$")
        hashes = db.scalars(select(AuthSession.token_hash)).all()
        assert hashes and token not in hashes


def test_registration_creates_pending_user(client) -> None:
    response = client.post("/v1/auth/register", json={"username": "Alice", "password": PASSWORD})
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "alice" and not body["is_authorized"] and not body["is_admin"]
    assert client.post("/v1/auth/register", json={"username": "ALICE", "password": PASSWORD}).status_code == 409
    assert client.post("/v1/auth/register", json={"username": "a b c", "password": PASSWORD}).status_code == 422
    assert client.post("/v1/auth/register", json={"username": "bob", "password": "short"}).status_code == 422


def test_registration_can_be_disabled(tmp_path) -> None:
    with make_client(tmp_path, allow_registration=False) as c:
        assert c.post("/v1/auth/register", json={"username": "alice", "password": PASSWORD}).status_code == 403


def test_login_failures(client) -> None:
    assert client.post("/v1/auth/login", json={"username": "admin", "password": "wrong-password"}).status_code == 401
    assert client.post("/v1/auth/login", json={"username": "nobody", "password": "wrong-password"}).status_code == 401


def test_pending_user_logs_in_but_cannot_save(client) -> None:
    client.post("/v1/auth/register", json={"username": "alice", "password": PASSWORD})
    response = client.post("/v1/auth/login", json={"username": "alice", "password": PASSWORD})
    assert response.status_code == 200
    assert response.json()["user"]["username"] == "alice" and response.json()["can_save"] is False


def test_cookie_and_bearer_are_accepted_and_bad_tokens_are_anonymous(client) -> None:
    token = admin_headers(client)["Authorization"].split()[1]
    client.cookies.set("compogen_session", token)
    assert client.get("/v1/auth/me").json()["user"]["username"] == "admin"
    client.cookies.clear()
    assert client.get("/v1/auth/me", headers={"Authorization": "Bearer nope"}).json() == {
        "user": None, "can_save": False, "expires_at": None}


def test_logout_ends_the_session(client) -> None:
    headers = admin_headers(client)
    assert client.post("/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/v1/auth/me", headers=headers).json()["user"] is None
    assert client.post("/v1/auth/logout").status_code == 204


def test_expired_session_is_anonymous_and_deleted(client) -> None:
    headers = admin_headers(client)
    with gateway(client).session() as db:
        for session in db.scalars(select(AuthSession)):
            session.expires_at = utcnow() - timedelta(seconds=1)
    assert client.get("/v1/auth/me", headers=headers).json()["user"] is None
    with gateway(client).session() as db:
        assert db.scalars(select(AuthSession)).all() == []


def test_change_own_password(client) -> None:
    headers = make_user(client, "alice")
    other = login(client, "alice", PASSWORD)
    bad = client.post("/v1/auth/password", json={"current_password": "wrong-pass", "new_password": "new-password-1"},
                      headers=headers)
    assert bad.status_code == 403
    ok = client.post("/v1/auth/password", json={"current_password": PASSWORD, "new_password": "new-password-1"},
                     headers=headers)
    assert ok.status_code == 204
    assert client.get("/v1/auth/me", headers=headers).json()["user"]["username"] == "alice"  # kept
    assert client.get("/v1/auth/me", headers=other).json()["user"] is None  # other sessions ended
    login(client, "alice", "new-password-1")
    assert client.post("/v1/auth/password", json={"new_password": "new-password-2"}).status_code == 401


# --- authorization matrix ---------------------------------------------------------------------------


def _principals(client) -> dict[str, dict[str, str]]:
    client.post("/v1/auth/register", json={"username": "pending", "password": PASSWORD})
    return {
        "anonymous": {},
        "pending": login(client, "pending", PASSWORD),
        "user": make_user(client, "alice"),
        "admin": admin_headers(client),
    }


SAVE_CALLS = [
    ("get", "/v1/generations", None),
    ("post", "/v1/generations", {"name": "x", "record": record()}),
    ("get", "/v1/evaluations", None),
    ("get", "/v1/feedback", None),
    ("post", "/v1/feedback", {"target_type": "generation", "target_id": "g", "rating": "up",
                              "snapshot": {"diagram": "x"}}),
    ("post", "/v1/feedback", {"target_type": "search", "target_id": "s", "rating": "down",
                              "snapshot": {"query": "q"}}),
]
ADMIN_CALLS = [("get", "/v1/admin/users", None), ("get", "/v1/admin/feedback", None)]


def test_authorization_matrix(client) -> None:
    principals = _principals(client)
    expected_save = {"anonymous": 401, "pending": 403, "user": None, "admin": None}
    expected_admin = {"anonymous": 401, "pending": 403, "user": 403, "admin": None}
    for name, headers in principals.items():
        for method, path, body in SAVE_CALLS:
            response = getattr(client, method)(path, headers=headers, **({"json": body} if body else {}))
            if expected_save[name] is None:
                assert response.status_code in (200, 201), (name, path, response.text)
            else:
                assert response.status_code == expected_save[name], (name, path)
        for method, path, body in ADMIN_CALLS:
            response = getattr(client, method)(path, headers=headers)
            assert response.status_code == (expected_admin[name] or 200), (name, path)
        assert client.get("/v1/capabilities", headers=headers).status_code == 200
        me = client.get("/v1/auth/me", headers=headers).json()
        assert me["can_save"] is (name in ("user", "admin"))


def test_revoked_user_loses_save_rights_immediately(client) -> None:
    headers = make_user(client, "alice")
    assert client.get("/v1/generations", headers=headers).status_code == 200
    uid = user_id(client, headers)
    client.patch(f"/v1/admin/users/{uid}", json={"is_authorized": False}, headers=admin_headers(client))
    assert client.get("/v1/generations", headers=headers).status_code == 403


# --- admin actions and safety rules -----------------------------------------------------------------


def test_admin_lists_and_manages_users(client) -> None:
    admin = admin_headers(client)
    client.post("/v1/auth/register", json={"username": "zed", "password": PASSWORD})
    listing = client.get("/v1/admin/users", headers=admin).json()
    assert [u["username"] for u in listing][0] == "zed"  # pending first
    zed = listing[0]["id"]
    assert client.patch(f"/v1/admin/users/{zed}", json={"is_admin": True}, headers=admin).json()["is_authorized"]
    assert client.patch(f"/v1/admin/users/{zed}", json={"is_admin": False}, headers=admin).json()["is_admin"] is False
    assert client.patch(f"/v1/admin/users/{zed}", json={"is_admin": True, "is_authorized": False},
                        headers=admin).status_code == 422
    assert client.patch("/v1/admin/users/missing", json={"is_admin": True}, headers=admin).status_code == 404


def test_admin_password_reset_ends_sessions(client) -> None:
    headers = make_user(client, "alice")
    uid = user_id(client, headers)
    response = client.post(f"/v1/admin/users/{uid}/password", json={"new_password": "reset-password-1"},
                           headers=admin_headers(client))
    assert response.status_code == 204
    assert client.get("/v1/auth/me", headers=headers).json()["user"] is None
    login(client, "alice", "reset-password-1")


def test_admin_cannot_lock_themselves_out_or_remove_the_last_admin(client) -> None:
    admin = admin_headers(client)
    admin_id = user_id(client, admin)
    for change in ({"is_admin": False}, {"is_authorized": False}):
        response = client.patch(f"/v1/admin/users/{admin_id}", json=change, headers=admin)
        assert response.status_code == 409, change
    assert client.delete(f"/v1/admin/users/{admin_id}", headers=admin).status_code == 409

    second = make_user(client, "second", admin=True)
    second_id = user_id(client, second)
    # Another admin can demote the first one; then the second is the last admin and is protected.
    assert client.patch(f"/v1/admin/users/{admin_id}", json={"is_admin": False}, headers=second).status_code == 200
    assert client.get("/v1/admin/users", headers=admin).status_code == 403
    # Through the API an admin can only hit the last-admin rule on themselves (self rule); the store
    # function also guards the case directly (defense in depth).
    from uml_generator.gateway import users

    with gateway(client).session() as db:
        last, other = db.get(User, second_id), db.get(User, admin_id)
        with pytest.raises(users.AccountError, match="last admin"):
            users.update_user(db, other, last, is_authorized=None, is_admin=False)
        with pytest.raises(users.AccountError, match="last admin"):
            users.delete_user(db, other, last)


def test_delete_user_cascades_their_data(client) -> None:
    headers = make_user(client, "alice")
    uid = user_id(client, headers)
    assert client.post("/v1/generations", json={"name": "g", "record": record()}, headers=headers).status_code == 201
    assert client.delete(f"/v1/admin/users/{uid}", headers=admin_headers(client)).status_code == 204
    assert client.get("/v1/auth/me", headers=headers).json()["user"] is None
    from uml_generator.gateway.models import GenerationRow

    with gateway(client).session() as db:
        assert db.scalars(select(GenerationRow)).all() == []
        assert db.get(User, uid) is None
