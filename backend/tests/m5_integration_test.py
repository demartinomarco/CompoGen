"""M5 gateway against real PostgreSQL and Redis (opt-in).

Run with a THROWAWAY database (the test downgrades it to an empty schema at the end)::

    COMPOGEN_DB_TESTS=1 DATABASE_URL=postgresql+psycopg://u:p@localhost:5432/db REDIS_URL=redis://localhost:6379/0 \
        pytest tests/m5_integration_test.py
"""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import inspect

from m5_support import Downstream, GEN, VALID_REQUEST, make_client, make_user, record, report
from uml_generator.gateway import database
from uml_generator.gateway.config import normalize_database_url

pytestmark = pytest.mark.skipif(
    os.environ.get("COMPOGEN_DB_TESTS") != "1" or not os.environ.get("DATABASE_URL"),
    reason="Opt-in: set COMPOGEN_DB_TESTS=1, DATABASE_URL (PostgreSQL) and optionally REDIS_URL.",
)


@pytest.fixture
def pg_url() -> str:
    url = normalize_database_url(os.environ["DATABASE_URL"])
    engine = database.make_engine(url)
    if database.current_revision(engine):
        database.downgrade(engine, "base")
    engine.dispose()
    yield url
    engine = database.make_engine(url)
    database.downgrade(engine, "base")
    engine.dispose()


def test_full_flow_on_postgres_and_redis(tmp_path, pg_url) -> None:
    redis_url = os.environ.get("REDIS_URL")
    downstream = Downstream()
    downstream.on("POST", f"{GEN}/v1/generate", record())
    with make_client(tmp_path, downstream, database_url=pg_url, redis_url=redis_url,
                     rate_limit_anonymous="3/minute") as client:
        gateway = client.app.state.gateway
        assert database.current_revision(gateway.engine) == "0002"
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext

        from uml_generator.gateway.models import Base
        from uml_generator.gateway.seed import seed_datasets

        with gateway.engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}),
                                    Base.metadata) == []
        with gateway.session() as db:
            assert seed_datasets(db).datasets == 2
        columns = {c["name"]: c for c in inspect(gateway.engine).get_columns("generations")}
        assert type(columns["resolved_config"]["type"]).__name__ == "JSONB"
        assert columns["created_at"]["type"].timezone is True

        alice = make_user(client, "alice")
        gid = client.post("/v1/generations", json={"name": "Shop", "record": record()}, headers=alice).json()["id"]
        assert client.get(f"/v1/generations/{gid}", headers=alice).json()["config"]["model"]["model"] == "qwen3.5-9b"
        eid = client.post("/v1/evaluations", json={"report": report(), "generation_id": gid}, headers=alice).json()["id"]
        fb = client.post("/v1/feedback", json={"target_type": "evaluation", "target_id": eid, "rating": "up"},
                         headers=alice)
        assert fb.status_code == 201 and fb.json()["linked"]
        client.delete(f"/v1/generations/{gid}", headers=alice)
        assert client.get(f"/v1/evaluations/{eid}", headers=alice).json()["generation_id"] is None

        if redis_url:
            assert gateway.limiter.check_storage()
            gateway.limiter.reset()
            # Unique client per run so leftovers in Redis don't matter.
            headers = {"X-Test": uuid.uuid4().hex}
            codes = [client.post("/v1/generate", json=VALID_REQUEST, headers=headers).status_code for _ in range(4)]
            assert codes == [200, 200, 200, 429]
            gateway.limiter.reset()
