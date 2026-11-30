"""Automatic recalibration in the evaluation service (`evaluation_api/autocalibration.py`).

The recalibration runners are fakes that only rewrite the provenance of the seeded calibration set, so the
tests cover the decisions (when to recalibrate), the writable calibration directory and the registry reload.
"""
from __future__ import annotations

import fcntl
import json
from pathlib import Path

import pytest

from uml_generator.domains.contracts import evaluation as contracts
from uml_generator.evaluation_api import autocalibration as auto
from uml_generator.evaluation_api.autocalibration import AutoCalibrator, Task
from uml_generator.evaluation_api.recalibration import calibration_path

EMBEDDING, JUDGE = "embeddinggemma-2", "qwen3.5-9b"
VERSION = "ds1-test"


def identity(file: str) -> dict:
    return {"served_model": file, "file": f"{file}.gguf", "quantization": "Q4_K_M"}


@pytest.fixture
def calibration_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A writable calibration directory in use by the registry; the shipped registry is restored after."""
    monkeypatch.setenv(contracts.CALIBRATION_DIR_ENV, str(tmp_path))
    contracts.reload_calibrations()
    yield tmp_path
    monkeypatch.delenv(contracts.CALIBRATION_DIR_ENV)
    contracts.reload_calibrations()


class FakeRunners(dict):
    """Records the calls; writes the current identity / dataset version into the seeded set's entries."""

    def __init__(self, identities: dict[str, dict | None], fail: set[str] = frozenset()):
        self.calls: list[str] = []
        self.identities, self.fail = identities, fail
        super().__init__({kind: self._runner for kind in auto.KIND_METRICS})

    def _runner(self, task: Task, fp: str, work_dir: Path, out_dir: Path, concurrency: int) -> None:
        self.calls.append(task.key)
        if task.kind in self.fail:
            raise RuntimeError("endpoint error")
        path = calibration_path(auto.KIND_FILE[task.kind], task.model, out_dir)
        raw = json.loads(path.read_text())  # seeded from the shipped set
        metrics = {m.value for m in auto.KIND_METRICS[task.kind]}
        for entry in raw["entries"]:
            if entry["metric"] in metrics:
                entry.update(model_identity=self.identities[task.model], dataset_version=VERSION)
        path.write_text(json.dumps(raw))


def make(directory: Path, identities: dict[str, dict | None], **kwargs) -> tuple[AutoCalibrator, FakeRunners]:
    runners = kwargs.pop("runners", None) or FakeRunners(identities)
    calibrator = AutoCalibrator(
        directory,
        tasks=lambda: [Task("embedding", EMBEDDING), Task("judge", JUDGE), Task("structural", EMBEDDING)],
        identity=lambda model: identities.get(model),
        dataset_version=lambda: VERSION,
        runners=runners,
        **kwargs,
    )
    return calibrator, runners


def test_first_start_recalibrates_entries_without_provenance_then_nothing(calibration_dir: Path) -> None:
    identities = {EMBEDDING: identity("emb"), JUDGE: identity("judge")}
    calibrator, runners = make(calibration_dir, identities)

    assert calibrator.run_once() == "up_to_date"
    assert runners.calls == [f"embedding:{EMBEDDING}", f"judge:{JUDGE}", f"structural:{EMBEDDING}"]
    assert all(t["status"] == "done" for t in calibrator.status()["tasks"].values())
    # written to the writable directory and loaded in-process; the shipped files are untouched
    found = contracts.find_calibration(contracts.MetricId.GRAPH_SIMILARITY, model=EMBEDDING,
                                       backend=auto.BACKEND)
    assert found is not None and found[1].model_identity == identity("emb")
    shipped = json.loads(calibration_path("judge", JUDGE, auto._package_calibration_dir()).read_text())
    assert all(e.get("model_identity") is None for e in shipped["entries"])

    # already calibrated with this configuration: nothing runs
    assert calibrator.run_once() == "up_to_date"
    assert len(runners.calls) == 3
    assert {t["status"] for t in calibrator.status()["tasks"].values()} == {"up_to_date"}


def test_seeding_keeps_the_other_entries_of_the_set(calibration_dir: Path) -> None:
    identities = {EMBEDDING: identity("emb"), JUDGE: identity("judge")}
    calibrator, _ = make(calibration_dir, identities, runners=FakeRunners(identities, fail={"structural"}))
    calibrator.run_once()
    written = json.loads(calibration_path("embedding", EMBEDDING, calibration_dir).read_text())
    metrics = {e["metric"] for e in written["entries"]}
    assert {"embedding_spec", "embedding_reference", "graph_similarity"} <= metrics


def test_a_changed_served_model_recalibrates_only_that_model(calibration_dir: Path) -> None:
    identities = {EMBEDDING: identity("emb"), JUDGE: identity("judge")}
    calibrator, runners = make(calibration_dir, identities)
    calibrator.run_once()
    runners.calls.clear()

    identities[JUDGE] = identity("judge-q8")  # a different file served under the same name
    assert calibrator.run_once() == "up_to_date"
    assert runners.calls == [f"judge:{JUDGE}"]
    assert "recalibration needed" in calibrator.status()["tasks"][f"judge:{JUDGE}"]["reason"]


def test_an_identity_recorded_with_fewer_fields_is_recalibrated(calibration_dir: Path) -> None:
    identities = {EMBEDDING: {"served_model": EMBEDDING}, JUDGE: {"served_model": JUDGE}}  # names only
    calibrator, runners = make(calibration_dir, identities)
    calibrator.run_once()
    runners.calls.clear()

    identities.update({EMBEDDING: {**identity("emb"), "served_model": EMBEDDING},  # now with file / quantization
                       JUDGE: {**identity("judge"), "served_model": JUDGE}})
    calibrator.run_once()
    assert len(runners.calls) == 3
    assert "model identity incomplete" in calibrator.status()["tasks"][f"judge:{JUDGE}"]["reason"]
    runners.calls.clear()
    calibrator.run_once()
    assert runners.calls == []


def test_a_changed_dataset_recalibrates_everything(calibration_dir: Path) -> None:
    identities = {EMBEDDING: identity("emb"), JUDGE: identity("judge")}
    calibrator, runners = make(calibration_dir, identities)
    calibrator.run_once()
    runners.calls.clear()
    calibrator._dataset_version = lambda: "ds1-changed"
    calibrator.run_once()
    assert len(runners.calls) == 3


def test_unknown_identity_waits_and_retries(calibration_dir: Path) -> None:
    identities: dict = {EMBEDDING: None, JUDGE: None}  # endpoint unreachable
    calibrator, runners = make(calibration_dir, identities)
    assert calibrator.run_once() == "waiting"
    assert runners.calls == []
    identities.update({EMBEDDING: identity("emb"), JUDGE: identity("judge")})
    assert calibrator.run_once() == "up_to_date"
    assert len(runners.calls) == 3


def test_a_failure_is_reported_and_retried(calibration_dir: Path) -> None:
    identities = {EMBEDDING: identity("emb"), JUDGE: identity("judge")}
    runners = FakeRunners(identities, fail={"judge"})
    calibrator, _ = make(calibration_dir, identities, runners=runners)
    assert calibrator.run_once() == "error"
    assert calibrator.status()["tasks"][f"judge:{JUDGE}"]["status"] == "error"
    runners.fail = set()
    runners.calls.clear()
    assert calibrator.run_once() == "up_to_date"
    assert runners.calls == [f"judge:{JUDGE}"]


def test_another_process_holding_the_lock_defers_the_run(calibration_dir: Path) -> None:
    identities = {EMBEDDING: identity("emb"), JUDGE: identity("judge")}
    calibrator, runners = make(calibration_dir, identities)
    with (calibration_dir / ".autocalibration.lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert calibrator.run_once() == "waiting"
    assert runners.calls == []


def test_a_judge_with_an_icsa_calibration_is_left_alone(calibration_dir: Path) -> None:
    status, reason = auto.check_task(Task("judge", "Qwen3-8B-Q4_K_M"), identity=identity("q"),
                                     dataset_version=VERSION)
    assert status == "skipped" and "icsa2027-llm-judge" in reason
    status, reason = auto.check_task(Task("judge", "unknown-model"), identity=identity("u"),
                                     dataset_version=VERSION)
    assert status == "needed" and "no llm_judge_spec calibration" in reason


def test_from_env_needs_a_calibration_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert AutoCalibrator.from_env() is None  # conftest unsets COMPOGEN_CALIBRATION_DIR
    monkeypatch.setenv(contracts.CALIBRATION_DIR_ENV, str(tmp_path))
    monkeypatch.setenv(auto.INTERVAL_ENV, "30")
    calibrator = AutoCalibrator.from_env()
    assert calibrator is not None and calibrator.interval_seconds == 30
    monkeypatch.setenv(auto.AUTO_CALIBRATION_ENV, "0")
    assert AutoCalibrator.from_env() is None


def test_writable_dir_replaces_shipped_files_of_the_same_name(calibration_dir: Path) -> None:
    shipped = calibration_path("judge", JUDGE, auto._package_calibration_dir())
    raw = json.loads(shipped.read_text())
    raw["version"] = "2099-01-01"
    (calibration_dir / shipped.name).write_text(json.dumps(raw))
    sets = {c.id: c for c in contracts.load_calibration_sets()}
    assert sets[raw["id"]].version == "2099-01-01"
    assert len(sets) == len(contracts.load_calibration_sets(auto._package_calibration_dir()))


def test_fingerprint_follows_the_configuration() -> None:
    task = Task("judge", JUDGE)
    base = auto.fingerprint(task, identity("a"), VERSION)
    assert base == auto.fingerprint(task, identity("a"), VERSION)
    assert base != auto.fingerprint(task, identity("b"), VERSION)
    assert base != auto.fingerprint(task, identity("a"), "ds1-other")


def test_health_reports_the_calibrator(monkeypatch: pytest.MonkeyPatch, calibration_dir: Path) -> None:
    from fastapi.testclient import TestClient

    from uml_generator.services.evaluation import app as service

    calibrator, _ = make(calibration_dir, {EMBEDDING: None, JUDGE: None})
    calibrator.run_once()
    monkeypatch.setattr(service, "_CALIBRATOR", calibrator)
    details = TestClient(service.app).get("/health").json()["details"]
    assert details["auto_calibration"]["state"] == "waiting"
