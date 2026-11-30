"""Automatic recalibration in the evaluation service (startup + periodic check), in a background thread.

At startup and then every ``COMPOGEN_AUTO_CALIBRATION_INTERVAL_SECONDS`` (default 600) the calibrations of the
catalog's default **embedding** model (embedding metrics, then graph similarity) and default **llama.cpp judge**
are checked against the current configuration: the model identity served by the endpoint (``/v1/models``) and
the dataset version. A calibration is (re)computed with `recalibration` when

- there is no ``llamacpp-gguf`` entry for the model,
- an entry is stale (`stale_reason`: dataset version or served model changed), or
- an entry has no recorded model identity / dataset version (never recalibrated with provenance), or its
  recorded identity lacks fields the served model reports now (e.g. recorded before the file was known).

Otherwise nothing runs ("already calibrated with this configuration"). A judge whose calibration comes from an
ICSA set (backend-independent, found first by `find_calibration`) is left alone; API judges are never
recalibrated (no identity).

Results are written to ``COMPOGEN_CALIBRATION_DIR`` (a persistent volume in compose; its files replace the
shipped package-data files of the same name) and the registry is reloaded in-process, so new thresholds apply
without a restart. Shipped files are never written. Without ``COMPOGEN_CALIBRATION_DIR`` the automatic
recalibration is off (use ``run_remote_calibration``); ``COMPOGEN_AUTO_CALIBRATION=0`` turns it off too.

Raw caches (judge answers, structural cells, embedding vectors) are keyed by a fingerprint of the configuration
(model, served identity, dataset version), so an interrupted run resumes after a restart and a changed model is
never scored from old caches. A file lock keeps concurrent processes from calibrating the same directory.

Cost (2026-11-27): embeddings < 1 min, judge ~7 min, graph similarity ~40 min (CPU-bound, shares the graph
worker processes with evaluation requests). Stale entries keep being reported as stale until the new
calibration is written; entries without provenance keep being applied meanwhile.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from uml_generator.domains.contracts.common import CalibrationBackend
from uml_generator.domains.contracts.evaluation import (
    MetricId,
    calibration_dir,
    current_calibrations,
    find_calibration,
    reload_calibrations,
    stale_reason,
)
from uml_generator.env import redact

logger = logging.getLogger(__name__)

AUTO_CALIBRATION_ENV = "COMPOGEN_AUTO_CALIBRATION"
INTERVAL_ENV = "COMPOGEN_AUTO_CALIBRATION_INTERVAL_SECONDS"
CONCURRENCY_ENV = "COMPOGEN_AUTO_CALIBRATION_CONCURRENCY"
DEFAULT_INTERVAL_SECONDS = 600.0
DEFAULT_CONCURRENCY = 4
FINGERPRINT_VERSION = 1
"""Bump when the calibration procedure changes in a way the fingerprint inputs don't capture."""

BACKEND = CalibrationBackend.LLAMACPP_GGUF
KIND_METRICS: dict[str, tuple[MetricId, ...]] = {
    "embedding": (MetricId.EMBEDDING_SPEC, MetricId.EMBEDDING_REFERENCE),
    "judge": (MetricId.LLM_JUDGE_SPEC, MetricId.LLM_JUDGE_REFERENCE),
    "structural": (MetricId.GRAPH_SIMILARITY,),
}
KIND_ORDER = ("embedding", "judge", "structural")  # cheapest first
KIND_FILE = {"embedding": "embedding", "structural": "embedding", "judge": "judge"}  # calibration set file


def _flag(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() not in ("0", "false", "no", "off")


def _number(name: str, default: float, minimum: float) -> float:
    try:
        return max(minimum, float(os.environ.get(name) or default))
    except ValueError:
        return default


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {redact(str(exc))}" if str(exc) else type(exc).__name__


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Task:
    kind: str  # embedding | structural | judge
    model: str

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.model}"


@dataclass
class TaskState:
    status: str = "pending"  # pending | up_to_date | calibrating | done | waiting | skipped | error
    reason: str | None = None
    updated_at: str | None = None
    fingerprint: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        out = {"status": self.status, "updated_at": self.updated_at}
        if self.reason:
            out["reason"] = self.reason
        return {**out, **self.extra}


def fingerprint(task: Task, identity: dict[str, Any] | None, dataset_version: str | None) -> str:
    """Hash of the configuration a calibration is computed for (keys the raw caches)."""
    payload = {"v": FINGERPRINT_VERSION, "kind": task.kind, "model": task.model, "identity": identity,
               "dataset_version": dataset_version}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


def check_task(
    task: Task,
    *,
    identity: dict[str, Any] | None,
    dataset_version: str | None,
    calibrations: tuple | None = None,
) -> tuple[str, str | None]:
    """(status, reason) of a task: ``up_to_date``, ``needed`` or ``skipped``."""
    calibrations = calibrations if calibrations is not None else current_calibrations()
    for metric in KIND_METRICS[task.kind]:
        found = find_calibration(metric, model=task.model, backend=BACKEND, calibrations=calibrations)
        if found is None:
            return "needed", f"no {metric.value} calibration for {task.model}"
        info, entry = found
        if task.kind == "judge" and info.backend != BACKEND:
            return "skipped", f"{metric.value} uses the backend-independent calibration {info.id}"
        reason = stale_reason(entry, model_identity=identity, dataset_version=dataset_version)
        if reason:
            return "needed", f"{metric.value}: {reason}"
        if entry.model_identity is None:
            return "needed", f"{metric.value}: model identity not recorded"
        missing = _missing_identity_fields(entry.model_identity, identity)
        if missing:
            return "needed", f"{metric.value}: model identity incomplete (now also known: {', '.join(missing)})"
        if entry.dataset_version is None:
            return "needed", f"{metric.value}: dataset version not recorded"
    return "up_to_date", None


def _missing_identity_fields(recorded: dict[str, Any], current: dict[str, Any] | None) -> list[str]:
    """Identity fields the served model reports now but the calibration didn't record (a swap of those
    would go unnoticed)."""
    from uml_generator.domains.model_identity import IDENTITY_FIELDS

    if not current:
        return []
    return [k for k in IDENTITY_FIELDS if current.get(k) is not None and recorded.get(k) is None]


# --------------------------------------------------------------------------------------------------
# Default runners (the real recalibration; tests inject fakes)
# --------------------------------------------------------------------------------------------------


def _embedder(model: str, fp: str) -> Any:
    from uml_generator.inference.clients.remote_embedding_client import RemoteEmbeddingClient

    client = RemoteEmbeddingClient.from_env(model)
    client.cache_key = f"{client.cache_key}|{fp}"  # vectors of this served model only
    return client


def _run_embedding(task: Task, fp: str, work_dir: Path, out_dir: Path, concurrency: int) -> None:
    from uml_generator.evaluation_api import recalibration

    recalibration.calibrate_embedding(task.model, embedder=_embedder(task.model, fp), work_dir=work_dir,
                                      out_dir=out_dir)


def _run_structural(task: Task, fp: str, work_dir: Path, out_dir: Path, concurrency: int) -> None:
    from uml_generator.evaluation_api import recalibration

    recalibration.calibrate_structural(task.model, embedder=_embedder(task.model, fp), work_dir=work_dir,
                                       out_dir=out_dir, concurrency=concurrency)


def _run_judge(task: Task, fp: str, work_dir: Path, out_dir: Path, concurrency: int) -> None:
    from uml_generator.evaluation_api import recalibration

    recalibration.calibrate_judge(task.model, work_dir=work_dir, out_dir=out_dir, concurrency=concurrency)


Runner = Callable[[Task, str, Path, Path, int], None]
DEFAULT_RUNNERS: dict[str, Runner] = {"embedding": _run_embedding, "structural": _run_structural,
                                      "judge": _run_judge}


def _default_tasks() -> list[Task]:
    """Tasks for the catalog's default embedding model and llama.cpp judge."""
    from uml_generator.domains.capabilities import ModelRole
    from uml_generator.services.common import get_model_catalog

    catalog = get_model_catalog()
    tasks: list[Task] = []
    embedding = catalog.default(ModelRole.EMBEDDING)
    if embedding and embedding.model and _is_llamacpp(embedding.model_host):
        tasks += [Task("embedding", embedding.model), Task("structural", embedding.model)]
    judge = catalog.default(ModelRole.JUDGE)
    if judge and judge.model and _is_llamacpp(judge.model_host):
        tasks.append(Task("judge", judge.model))
    return sorted(tasks, key=lambda t: KIND_ORDER.index(t.kind))


def _is_llamacpp(host: Any) -> bool:
    return host is None or getattr(host, "value", host) == "llamacpp"


def _served_identity(model: str) -> dict[str, Any] | None:
    from uml_generator.domains.model_identity import served_model_identity

    return served_model_identity(model)


def _dataset_version() -> str | None:
    from uml_generator.storage.dataset_version import current_dataset_version

    return current_dataset_version()


def _package_calibration_dir() -> Path:
    from uml_generator.evaluation_api.calibration_io import DATA_DIR

    return DATA_DIR


# --------------------------------------------------------------------------------------------------
# Background calibrator
# --------------------------------------------------------------------------------------------------


class AutoCalibrator:
    """Checks the calibrations at startup and periodically; recalibrates what the configuration requires."""

    def __init__(
        self,
        out_dir: Path,
        *,
        interval_seconds: float = DEFAULT_INTERVAL_SECONDS,
        concurrency: int = DEFAULT_CONCURRENCY,
        tasks: Callable[[], list[Task]] = _default_tasks,
        identity: Callable[[str], dict[str, Any] | None] = _served_identity,
        dataset_version: Callable[[], str | None] = _dataset_version,
        runners: dict[str, Runner] | None = None,
        shipped_dir: Path | None = None,
        reload: Callable[[], Any] = reload_calibrations,
    ) -> None:
        self.out_dir = Path(out_dir)
        self.interval_seconds = interval_seconds
        self.concurrency = concurrency
        self._tasks = tasks
        self._identity = identity
        self._dataset_version = dataset_version
        self._runners = runners or DEFAULT_RUNNERS
        self._shipped_dir = shipped_dir
        self._reload = reload
        self.state = "idle"  # idle | checking | calibrating | up_to_date | waiting | error
        self.message: str | None = None
        self.current: str | None = None
        self.last_check_at: str | None = None
        self.next_check_at: float | None = None
        self.tasks: dict[str, TaskState] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ control

    @classmethod
    def from_env(cls) -> AutoCalibrator | None:
        """The calibrator configured by the environment, or None when automatic recalibration is off."""
        directory = calibration_dir()
        if not _flag(AUTO_CALIBRATION_ENV) or directory is None:
            return None
        return cls(
            directory,
            interval_seconds=_number(INTERVAL_ENV, DEFAULT_INTERVAL_SECONDS, 1.0),
            concurrency=int(_number(CONCURRENCY_ENV, DEFAULT_CONCURRENCY, 1)),
        )

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="auto-calibration", daemon=True)
            self._thread.start()

    def stop(self, timeout: float | None = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def status(self) -> dict[str, Any]:
        out: dict[str, Any] = {"state": self.state, "last_check_at": self.last_check_at,
                               "tasks": {k: v.as_dict() for k, v in self.tasks.items()}}
        if self.current:
            out["current"] = self.current
        if self.message:
            out["message"] = self.message
        if self.next_check_at is not None and self.state != "calibrating":
            out["next_check_in_s"] = max(0, round(self.next_check_at - time.monotonic()))
        return out

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self.next_check_at = time.monotonic() + self.interval_seconds
            if self._stop.wait(self.interval_seconds):
                return

    # ------------------------------------------------------------------ work

    def run_once(self) -> str:
        """One check (and the recalibrations it requires). Returns the resulting state."""
        self.last_check_at = _now()
        self.state, self.message = "checking", None
        try:
            tasks = self._tasks()
            version = self._dataset_version()
        except Exception as exc:  # noqa: BLE001 - e.g. catalog unavailable: next check
            return self._set("error", f"Check failed ({_describe(exc)}).")

        pending: list[tuple[Task, str, str]] = []
        for task in tasks:
            state = self.tasks.setdefault(task.key, TaskState())
            identity = self._identity(task.model)
            if identity is None:
                self._task(state, "waiting", "served model identity unavailable (endpoint unreachable or model "
                           "not served)")
                continue
            status, reason = check_task(task, identity=identity, dataset_version=version)
            fp = fingerprint(task, identity, version)
            if status == "needed":
                self._task(state, "pending", reason, fingerprint=fp)
                pending.append((task, fp, reason or ""))
            else:
                self._task(state, status, reason, fingerprint=fp)

        if not pending:
            waiting = [k for k, s in self.tasks.items() if s.status == "waiting"]
            if waiting:
                return self._set("waiting", f"Retrying in {self.interval_seconds:.0f} s: {', '.join(waiting)}.")
            return self._set("up_to_date", None)

        lock = self._acquire_lock()
        if lock is None:
            return self._set("waiting", "Another process is recalibrating this directory.")
        failed = False
        try:
            for task, fp, reason in pending:
                if self._stop.is_set():
                    break
                state = self.tasks[task.key]
                failed |= not self._calibrate(task, fp, reason, state)
        finally:
            self.current = None
            lock.close()
        if failed:
            return self._set("error", f"A recalibration failed; retrying in {self.interval_seconds:.0f} s.")
        return self._set("up_to_date", None)

    def _calibrate(self, task: Task, fp: str, reason: str, state: TaskState) -> bool:
        self.state, self.current = "calibrating", task.key
        self._task(state, "calibrating", reason, fingerprint=fp)
        logger.info("Recalibrating %s (%s).", task.key, reason)
        started = time.perf_counter()
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            self._seed(task)
            work_dir = self.out_dir / "work" / f"{task.kind}-{task.model.replace('/', '_')}-{fp}"
            self._runners[task.kind](task, fp, work_dir, self.out_dir, self.concurrency)
            self._reload()
        except Exception as exc:  # noqa: BLE001 - reported; the next check retries (caches resume)
            message = _describe(exc)
            logger.error("Recalibration of %s failed (%s).", task.key, message)
            self._task(state, "error", f"{reason}; failed: {message}", fingerprint=fp)
            return False
        seconds = round(time.perf_counter() - started)
        logger.info("Recalibrated %s in %d s.", task.key, seconds)
        self._task(state, "done", reason, fingerprint=fp, seconds=seconds)
        return True

    def _seed(self, task: Task) -> None:
        """Copies the shipped set into the writable directory before the first write, so a partial
        recalibration (e.g. embedding before structural) keeps the other entries of the set."""
        from uml_generator.evaluation_api.recalibration import calibration_path

        target = calibration_path(KIND_FILE[task.kind], task.model, self.out_dir)
        if target.exists():
            return
        shipped = calibration_path(KIND_FILE[task.kind], task.model, self._shipped_dir or _package_calibration_dir())
        if shipped.exists():
            shutil.copyfile(shipped, target)

    def _acquire_lock(self) -> Any:
        import fcntl

        self.out_dir.mkdir(parents=True, exist_ok=True)
        handle = (self.out_dir / ".autocalibration.lock").open("w")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return None
        return handle  # released on close

    def _task(self, state: TaskState, status: str, reason: str | None, *, fingerprint: str | None = None,
              **extra: Any) -> None:
        state.status, state.reason, state.updated_at = status, reason, _now()
        if fingerprint:
            state.fingerprint = fingerprint
        state.extra = extra

    def _set(self, state: str, message: str | None) -> str:
        self.state, self.message = state, message
        if message:
            (logger.warning if state == "error" else logger.info)("Auto-calibration: %s", message)
        return state
