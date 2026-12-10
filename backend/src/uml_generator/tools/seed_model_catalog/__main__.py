"""Seeds the writable model catalog overlay on first start-up (idempotent; a no-op afterwards).

The admin model management (the gateway's ``PATCH /v1/admin/models``) and the capability probe write
their changes back to the overlay file. In a containerized deployment that file must live on a writable
volume: compose mounts the ``model-catalog`` volume at ``/data/model-catalog`` and points
``COMPOGEN_MODELS_PATH`` at ``/data/model-catalog/models.json`` for the services that read or write the
catalog (api, generation, evaluation). On the very first ``docker compose up`` the fresh volume is
empty — this step (an ``init-db`` run-step) copies the packaged default overlay
(``uml_generator/data/models.json``) there, atomically, so every service starts from the same shipped
defaults and later admin edits persist across image rebuilds. A later run finds the file and keeps it.

Run manually with ``python -m uml_generator.tools.seed_model_catalog`` (reads ``$COMPOGEN_MODELS_PATH``).
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from uml_generator.domains.capabilities import MODELS_PATH_ENV, packaged_models_path


def seed(path: Path, packaged: Path | None = None) -> str | None:
    """Copy the packaged overlay to ``path`` if — and only if — ``path`` does not exist yet.

    Args:
        path: The configured overlay path (``$COMPOGEN_MODELS_PATH``).
        packaged: The packaged default overlay (tests replace it); defaults to the installed copy.

    Returns:
        A one-line description of what happened, or ``None`` when there was nothing to do.
    """
    if path.is_file():
        return None
    source = packaged if packaged is not None else packaged_models_path()
    if not source.is_file():
        raise FileNotFoundError(f"No packaged model catalog to seed from (looked in {source}).")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic: a concurrent reader (or a second service seeding at the same time) never sees a
    # half-written file — os.replace swaps the whole directory entry in one step.
    temporary = path.with_name(f".{path.name}.seed-tmp-{os.getpid()}")
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return f"seeded {path} from {source}"


def main() -> None:
    """Runs the tool."""
    configured = os.environ.get(MODELS_PATH_ENV, "").strip()
    if not configured:
        print(f"{MODELS_PATH_ENV} is unset: the services use the packaged overlay; nothing to seed.")
        return
    try:
        message = seed(Path(configured).expanduser())
    except (FileNotFoundError, OSError) as exc:
        print(f"seed_model_catalog: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"seed_model_catalog: {message}" if message
          else f"seed_model_catalog: {Path(configured).expanduser()} already exists; keeping it.")


if __name__ == "__main__":
    main()