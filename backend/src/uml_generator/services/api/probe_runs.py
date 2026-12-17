"""Capability-check runs started from the admin UI (``POST/GET /v1/admin/models/probe``).

Probing loads models into VRAM one at a time (llama-swap evicts whatever is loaded) and rewrites
``models.json`` from the results, so at most one run is active at a time — and the admin model
updates are refused while one runs (409): the run writes the file from its own snapshot and would
clobber concurrent edits. The run state lives in this process only; a restart forgets the last run
(the results themselves are persisted in ``models.json`` by the probe write-back).
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from uml_generator.domains import capabilities
from uml_generator.domains.capabilities import ModelsFileError
from uml_generator.domains.capability_probe import ProbeReport, probe_and_update
from uml_generator.domains.contracts.catalog import ProbeResultInfo, ProbeRunStatus
from uml_generator.domains.models import ModelHost

logger = logging.getLogger(__name__)

_lock = threading.RLock()
"""Guards ``_run`` and ``_thread``; reentrant because ``start`` reports the fresh run via ``status``."""

_thread: threading.Thread | None = None
_run: _Run | None = None


@dataclass
class _Run:
    started_at: datetime
    finished_at: datetime | None = None
    note: str | None = None
    error: str | None = None
    report: ProbeReport | None = None


def is_running() -> bool:
    """True while a capability-check run is active (the admin model updates refuse in that window)."""
    with _lock:
        return _thread is not None and _thread.is_alive()


def start(*, all_active: bool = False, models: list[str] | None = None) -> ProbeRunStatus | None:
    """Start a background run; ``None`` when one is already active.

    ``models`` probes exactly those ids (forced). Otherwise the run checks the *active* (visible)
    llama.cpp models: ``all_active`` re-probes all of them, the default probes only the ones whose
    capabilities are not verified yet — the automatic check the startup probe (``COMPOGEN_MODEL_PROBE``)
    runs, on demand.
    """
    global _thread, _run
    with _lock:
        if _thread is not None and _thread.is_alive():
            return None
        _run = _Run(started_at=datetime.now(timezone.utc))
        _thread = threading.Thread(target=_worker, args=(all_active, models), daemon=True,
                                   name="admin-model-probe")
        _thread.start()
        logger.info("Admin capability check started (all_active=%s, models=%s).", all_active, models)
        return _status()


def status() -> ProbeRunStatus | None:
    """The last (or running) run, or ``None`` when none ran in this process."""
    with _lock:
        return _status()


def _status() -> ProbeRunStatus | None:
    """``status`` with the lock held (``start`` reports the fresh run without re-acquiring)."""
    run = _run
    if run is None:
        return None
    report = run.report
    return ProbeRunStatus(
        state="running" if (_thread is not None and _thread.is_alive()) else "finished",
        started_at=run.started_at,
        finished_at=run.finished_at,
        note=run.note,
        error=run.error,
        results=[ProbeResultInfo(model=r.model, status=r.status.value, error=r.error)
                 for r in report.results] if report else [],
        skipped=list(report.skipped) if report else [],
        excluded=list(report.excluded) if report else [],
        written=report.written if report else False,
    )


def _finish(note: str | None = None, error: str | None = None, report: ProbeReport | None = None) -> None:
    global _run
    with _lock:
        if _run is not None:
            _run.note = note
            _run.error = error
            _run.report = report
            _run.finished_at = datetime.now(timezone.utc)


def _worker(all_active: bool, models: list[str] | None) -> None:
    try:
        if models is None:
            try:
                catalog = capabilities.get_catalog()
            except ModelsFileError as exc:
                _finish(error=str(exc))
                return
            active = [m for m in catalog.visible_models() if m.model_host == ModelHost.LLAMACPP]
            targets = active if all_active else [m for m in active if m.unverified]
            models = [m.model for m in targets]
            if not models:
                _finish(note=("Nothing to check: every active model is verified." if not all_active
                              else "No active llama.cpp model to check."))
                return
        if not models:
            _finish(note="No models to check.")
            return
        report = probe_and_update(mode="all", only=models)
        _finish(report=report, error=report.error)
        if report.error:
            logger.warning("Admin capability check: %s", report.error)
    except Exception:  # noqa: BLE001 - the thread must not die silently; the UI shows the error
        logger.exception("Admin capability check crashed.")
        _finish(error="The capability check crashed; see the gateway logs.")
