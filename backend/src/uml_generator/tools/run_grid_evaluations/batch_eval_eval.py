from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from uml_generator.core.uml_evaluator import run_evaluation
from uml_generator.utils.config import settings


def apply_params(params: Dict[str, Any]) -> None:
    for k, v in params.items():
        if isinstance(k, str):
            settings.set(k, v)


def run_eval_once(
    *,
    logger: logging.Logger,
    dry_run: bool,
    run_type: str,
    experiments_location: Path,
    base_params: Dict[str, Any],
    syntax_check: bool,
    graph_comparison: bool,
    graph_masking: bool,
    semantic_evaluation: bool,
    embedding_matrix: bool,
    text_code_embedding_similarity: bool,
    semantic_eval_type: Optional[str] = None,
) -> None:
    logger.info("=== Evaluation: %s ===", run_type)
    logger.info("Experiments location: %s", experiments_location)

    apply_params(base_params)

    settings.set("Evaluation.experiments_location", str(experiments_location))
    settings.set("Evaluation.from_date", None)
    settings.set("Evaluation.to_date", None)

    settings.set("Evaluation.syntax_check", bool(syntax_check))
    settings.set("Evaluation.graph_comparison", bool(graph_comparison))
    settings.set("Evaluation.graph_masking", bool(graph_masking))
    settings.set("Evaluation.semantic_evaluation", bool(semantic_evaluation))
    settings.set("Evaluation.embedding_matrix", bool(embedding_matrix))
    settings.set("Evaluation.text_code_embedding_similarity", bool(text_code_embedding_similarity))

    if semantic_eval_type is not None:
        settings.set("Evaluation.semantic_evaluation_type", semantic_eval_type)

    settings.set("RUN.run_type", run_type)

    logger.info(
        "Flags: syntax_check=%s graph_comparison=%s graph_masking=%s semantic_evaluation=%s embedding_matrix=%s text_code_embedding_similarity=%s semantic_eval_type=%s",
        syntax_check,
        graph_comparison,
        graph_masking,
        semantic_evaluation,
        embedding_matrix,
        text_code_embedding_similarity,
        semantic_eval_type,
    )

    if dry_run:
        logger.info("[dry-run] Would call run_evaluation() now.")
        return

    run_evaluation()
    logger.info("Finished evaluation: %s", run_type)
