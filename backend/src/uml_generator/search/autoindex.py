"""Index build at search-service startup, in a background thread.

On start the active index (Elasticsearch alias or in-memory snapshot) is compared with the expected version
(dataset version + embedding model + schema + documents, ``indexer.plan_index``):

- up to date → ``ready``;
- missing or stale → full build in the background (state ``indexing``). A stale index keeps answering
  until the new one is activated (alias switch); with no index, search answers 503;
- embedding endpoint unreachable → a **lexical-only** index of the current data (state ``lexical``: lexical
  modes and item details work, semantic/structural answer 503) and a full build is retried every
  ``SEARCH_INDEX_RETRY_SECONDS`` (default 600) until it succeeds, then the aliases are switched;
- other failures (e.g. Elasticsearch down) → state ``error`` and the same periodic retry.

Log and status messages carry the exception type and a redacted message only (``env.redact``): never
endpoint hosts. ``SEARCH_AUTO_INDEX=0`` disables the startup build (use ``build_search_index``).
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from uml_generator.env import redact
from uml_generator.search.backend import SearchBackend
from uml_generator.search.embedding import SearchEmbedder

logger = logging.getLogger(__name__)

AUTO_INDEX_ENV = "SEARCH_AUTO_INDEX"
RETRY_ENV = "SEARCH_INDEX_RETRY_SECONDS"
DEFAULT_RETRY_SECONDS = 600.0


def auto_index_enabled() -> bool:
    return os.environ.get(AUTO_INDEX_ENV, "1").strip().lower() not in ("0", "false", "no", "off")


def retry_seconds_from_env() -> float:
    try:
        return max(1.0, float(os.environ.get(RETRY_ENV) or DEFAULT_RETRY_SECONDS))
    except ValueError:
        return DEFAULT_RETRY_SECONDS


class EmbeddingsUnavailable(RuntimeError):
    """The embedder could not be created or failed during the build."""


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {redact(str(exc))}" if str(exc) else type(exc).__name__


class IndexBuilder:
    """Builds/refreshes the index in a background thread and reports its state for ``/health``."""

    def __init__(
        self,
        backend: SearchBackend,
        embedder_factory: Callable[[str], SearchEmbedder],
        embedding_model: str,
        *,
        retry_seconds: float = DEFAULT_RETRY_SECONDS,
        items: list[Any] | None = None,
        data_root: Path | None = None,
        snapshot: Path | None = None,
    ) -> None:
        self.backend = backend
        self.embedder_factory = embedder_factory
        self.embedding_model = embedding_model
        self.retry_seconds = retry_seconds
        self.items = items
        self.data_root = data_root
        self.snapshot = snapshot
        self.state = "idle"
        self.message: str | None = None
        self.next_retry_at: float | None = None
        self.started_at: str | None = None
        self.attempts = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ control

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self.state = "indexing"
            self.started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="search-index-builder", daemon=True)
            self._thread.start()

    def stop(self, timeout: float | None = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def wait(self, timeout: float | None = None, *, until: tuple[str, ...] = ("ready", "lexical", "error")) -> str:
        """Test helper: wait until the state is one of ``until`` (or the timeout)."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while self.state not in until and (deadline is None or time.monotonic() < deadline):
            time.sleep(0.01)
        return self.state

    @property
    def building(self) -> bool:
        return self.state == "indexing"

    def status(self) -> dict[str, Any]:
        info = self.backend_info()
        status: dict[str, Any] = {
            "state": self.state,
            "index_version": info.version if info else None,
            "lexical_only": bool(info.lexical_only) if info else None,
            "embedding_model": self.embedding_model,
            "started_at": self.started_at,
        }
        if self.message:
            status["message"] = self.message
        if self.next_retry_at is not None and self.state in ("lexical", "error"):
            status["next_retry_in_s"] = max(0, round(self.next_retry_at - time.monotonic()))
        return status

    def backend_info(self):
        try:
            return self.backend.current()
        except Exception:  # noqa: BLE001 - backend down: reported by the state
            return None

    # ------------------------------------------------------------------ work

    def _loop(self) -> None:
        while not self._stop.is_set():
            done = self.run_once()
            if done:
                return
            self.next_retry_at = time.monotonic() + self.retry_seconds
            if self._stop.wait(self.retry_seconds):
                return

    def run_once(self) -> bool:
        """One attempt; True when a full, up-to-date index is active (no retry needed)."""
        from uml_generator.search.indexer import build_index, plan_index

        self.attempts += 1
        try:
            plan = plan_index(self.backend, self.embedding_model, items=self.items, data_root=self.data_root)
            if plan.state == "ready":
                self._set("ready", None)
                return True
            if plan.state != "lexical":
                self._set("indexing", f"Building index {plan.version} ({plan.state}).")
            logger.info("Search index %s: %s; building %s in the background.",
                        plan.current.version if plan.current else "-", plan.state, plan.version)
            try:
                embedder = _GuardedBuildEmbedder(self.embedder_factory, self.embedding_model)
                build_index(self.backend, embedder, items=self.items, data_root=self.data_root)
            except EmbeddingsUnavailable as exc:
                logger.warning("Embeddings unavailable (%s); building a lexical-only index, full build retried "
                               "every %.0f s.", exc, self.retry_seconds)
                build_index(self.backend, None, items=self.items, data_root=self.data_root, lexical_only=True,
                            embedding_model=self.embedding_model)
                self._save_snapshot()
                self._set("lexical", f"Embeddings unavailable ({exc}); lexical-only index, retrying the full build.")
                return False
            self._save_snapshot()
            self._set("ready", None)
            return True
        except Exception as exc:  # noqa: BLE001 - e.g. Elasticsearch unreachable: retry later
            if self._ready_now():  # e.g. lost a race with a concurrent build (init-search) of the same version
                self._set("ready", None)
                return True
            message = _describe(exc)
            logger.error("Search index build failed (%s); retrying in %.0f s.", message, self.retry_seconds)
            self._set("error", f"Index build failed ({message}).")
            return False

    def _ready_now(self) -> bool:
        from uml_generator.search.indexer import plan_index

        try:
            return plan_index(self.backend, self.embedding_model, items=self.items,
                              data_root=self.data_root).state == "ready"
        except Exception:  # noqa: BLE001 - still failing: reported by the caller
            return False

    def _set(self, state: str, message: str | None) -> None:
        self.state, self.message = state, message
        if state == "ready":
            self.next_retry_at = None

    def _save_snapshot(self) -> None:
        if self.snapshot is None or not hasattr(self.backend, "save_snapshot"):
            return
        try:
            self.backend.save_snapshot(self.snapshot)
        except Exception as exc:  # noqa: BLE001 - the in-memory index still works
            logger.warning("Could not write the search snapshot (%s).", type(exc).__name__)


class _GuardedBuildEmbedder:
    """Creates the embedder lazily and turns every embedding failure into ``EmbeddingsUnavailable``."""

    def __init__(self, factory: Callable[[str], SearchEmbedder], model: str) -> None:
        self._factory = factory
        self.model_name = model
        self._inner: SearchEmbedder | None = None

    def _get(self) -> SearchEmbedder:
        if self._inner is None:
            try:
                self._inner = self._factory(self.model_name)
            except Exception as exc:  # e.g. LLAMA_CPP_BASE_URL not set
                raise EmbeddingsUnavailable(_describe(exc)) from exc
        return self._inner

    def embed_documents(self, texts, *, normalize: bool = True):
        inner = self._get()
        try:
            return inner.embed_documents(texts, normalize=normalize)
        except Exception as exc:
            raise EmbeddingsUnavailable(_describe(exc)) from exc

    def embed_query(self, text):
        inner = self._get()
        try:
            return inner.embed_query(text)
        except Exception as exc:
            raise EmbeddingsUnavailable(_describe(exc)) from exc
