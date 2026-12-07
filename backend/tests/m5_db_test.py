"""M5 gateway: migrations (SQLite), model/migration agreement, dataset seeding and the CLIs."""
from __future__ import annotations

import io
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, inspect, select

from uml_generator.gateway import database
from uml_generator.gateway.config import GatewaySettings, normalize_database_url
from uml_generator.gateway.models import Base, DatasetItemRow, DiagramRow, User
from uml_generator.gateway.seed import seed_datasets

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TABLES = {"users", "sessions", "datasets", "dataset_items", "diagrams", "generations", "evaluations", "feedback"}


@pytest.fixture
def engine(tmp_path):
    engine = database.make_engine(f"sqlite:///{tmp_path / 'db.sqlite3'}")
    yield engine
    engine.dispose()


def test_migrations_upgrade_and_downgrade_on_sqlite(engine) -> None:
    database.upgrade(engine)
    assert TABLES <= set(inspect(engine).get_table_names())
    assert database.current_revision(engine) == "0002"
    database.downgrade(engine, "base")
    assert not TABLES & set(inspect(engine).get_table_names())
    database.upgrade(engine)  # idempotent re-upgrade
    database.upgrade(engine)


def test_upgrade_from_0001_keeps_saved_generations(engine) -> None:
    from sqlalchemy import text

    database.upgrade(engine, "0001")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO users (id, username, password_hash, is_admin, is_authorized, created_at) "
            "VALUES ('u1', 'alice', 'h', 0, 1, '2026-11-26 00:00:00')"))
        connection.execute(text(
            "INSERT INTO generations (id, user_id, name, specification, model_host, model_id, resolved_config, "
            "adjustments, examples, excluded_item_ids, trace, best_effort, timings, token_usage, template_hashes, "
            "created_at, updated_at) VALUES ('g1', 'u1', 'old', 'spec', 'gemini', 'm', '{}', '[]', '[]', '[]', "
            "'[]', 0, '{}', '{}', '{}', '2026-11-26 00:00:00', '2026-11-26 00:00:00')"))
    database.upgrade(engine)
    assert database.current_revision(engine) == "0002"
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT id, name, output_rule FROM generations")).all()
    assert [tuple(r) for r in rows] == [("g1", "old", None)]
    database.downgrade(engine, "0001")
    assert "output_rule" not in {c["name"] for c in inspect(engine).get_columns("generations")}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM generations")).scalar() == 1


def test_migrations_match_the_models(engine) -> None:
    database.upgrade(engine)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}),
                                Base.metadata)
    assert diff == []


def test_in_memory_sqlite_works(tmp_path) -> None:
    engine = database.make_engine("sqlite://")
    database.upgrade(engine)
    with database.make_session_factory(engine).begin() as db:
        db.add(User(username="x", password_hash="h"))
    with database.make_session_factory(engine)() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1


def test_seed_datasets_is_idempotent(engine, monkeypatch) -> None:
    monkeypatch.chdir(BACKEND_ROOT)
    database.upgrade(engine)
    factory = database.make_session_factory(engine)
    with factory.begin() as db:
        first = seed_datasets(db, BACKEND_ROOT / "resources" / "data")
    with factory.begin() as db:
        second = seed_datasets(db, BACKEND_ROOT / "resources" / "data")
        assert first == second and first.datasets == 2 and first.items > 10
        assert db.scalar(select(func.count()).select_from(DiagramRow)) == first.diagrams
        tags = set(db.scalars(select(DiagramRow.tag)).all())
        assert {"base", "rename", "shuffle", "shuffle_rename"} <= tags
        item = db.get(DatasetItemRow, "se2_exams_20200904")
        assert item.specification and item.meta.get("application_domain") == "Education"
        bases = [d for d in item.diagrams if d.tag == "base"]
        assert [d.diagram_id for d in bases] == ["v0_base", "v1_base"]
        assert bases[0].meta["architectural_style"] == "Layered architecture"


def test_seeded_datasets_endpoint(tmp_path) -> None:
    from m5_support import make_client

    with make_client(tmp_path) as client:
        with client.app.state.gateway.session() as db:
            seed_datasets(db, BACKEND_ROOT / "resources" / "data")
        datasets = {d["name"]: d for d in client.get("/v1/datasets").json()}
    assert set(datasets) == {"lissa", "se2_exams"}
    se2 = next(i for i in datasets["se2_exams"]["items"] if i["id"] == "se2_exams_20200904")
    assert se2["base_diagram_ids"] == ["v0_base", "v1_base"]


def test_cli_migrate_seed_and_create_admin(tmp_path, monkeypatch, capsys) -> None:
    from uml_generator.tools.gateway_create_admin.__main__ import main as create_admin
    from uml_generator.tools.gateway_migrate.__main__ import main as migrate
    from uml_generator.tools.gateway_seed.__main__ import main as seed

    url = f"sqlite:///{tmp_path / 'cli.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("ADMIN_USERNAME", "root")
    monkeypatch.setenv("ADMIN_PASSWORD", "root-password-1")
    migrate([])
    assert "revision 0002" in capsys.readouterr().out
    seed(["--root", str(BACKEND_ROOT / "resources" / "data")])
    assert "Seeded 2 datasets" in capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO("other-password-1\n"))
    create_admin(["--username", "second", "--password-stdin"])
    out = capsys.readouterr().out
    assert "Created admin 'second'" in out and "other-password-1" not in out

    engine = database.make_engine(url)
    with database.make_session_factory(engine)() as db:
        admins = sorted(u.username for u in db.scalars(select(User).where(User.is_admin)))
    engine.dispose()
    assert admins == ["root", "second"]


def test_settings_from_env(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@db:5432/compogen")
    monkeypatch.setenv("RATE_LIMIT_USER", "5/second")
    monkeypatch.setenv("ALLOW_REGISTRATION", "false")
    monkeypatch.delenv("REDIS_URL", raising=False)
    settings = GatewaySettings.from_env()
    assert settings.database_url == "postgresql+psycopg://u:p@db:5432/compogen"
    assert settings.rate_limit_user == "5/second" and settings.allow_registration is False
    assert settings.redis_url is None
    assert "u:p@db" not in repr(settings)  # credentials stay out of logs
    assert normalize_database_url("sqlite:///x") == "sqlite:///x"
