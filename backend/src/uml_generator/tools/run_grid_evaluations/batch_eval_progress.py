from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Dict


def progress_file(tmp_base: Path) -> Path:
    return tmp_base / "batch_eval_progress.json"


def load_progress(tmp_base: Path, *, logger: logging.Logger) -> Dict[str, float]:
    path = progress_file(tmp_base)
    if not path.exists():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Could not read progress file %s: %s", path, e)
        return {}

    if not isinstance(data, dict):
        logger.warning("Ignoring invalid progress file %s (expected JSON object)", path)
        return {}

    out: Dict[str, float] = {}
    for k, v in data.items():
        if isinstance(k, str):
            try:
                out[k] = float(v)
            except Exception:
                pass
    return out


def save_progress(
    tmp_base: Path,
    done: Dict[str, float],
    *,
    logger: logging.Logger,
    dry_run: bool,
) -> None:
    if dry_run:
        return

    path = progress_file(tmp_base)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(done, indent=2, sort_keys=True), encoding="utf-8")
    tmp_path.replace(path)
    logger.info("Updated progress file: %s", path)


def semantic_progress_key(
    subset_key: str,
    semantic_eval_type: str,
    judge_key: str,
) -> str:
    # Keep llama_cpp self-eval compatible with the existing progress format:
    #   llama_cpp:models/...|intrinsic
    if judge_key == "llama_cpp":
        return f"{subset_key}|{semantic_eval_type}"

    return f"{judge_key}|{subset_key}|{semantic_eval_type}"


def artifact_progress_key(subset_key: str, artifact_kind: str) -> str:
    return f"{subset_key}|{artifact_kind}"


def mark_done(
    *,
    tmp_base: Path,
    done_evals: Dict[str, float],
    key: str,
    logger: logging.Logger,
    dry_run: bool,
) -> None:
    done_evals[key] = time.time()
    save_progress(tmp_base, done_evals, logger=logger, dry_run=dry_run)
