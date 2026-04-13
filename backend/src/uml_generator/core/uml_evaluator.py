import json
import logging
import math
import os
import shutil
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Tuple

import numpy as np
import torch
from jinja2 import Template
from joblib import Parallel, delayed

from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import (
    load_chat_template_examples_jsonl,
    load_data_to_evaluate,
    parse_timestamp,
)
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import ComponentDiagram, Graph, Parser
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.llm_providers.remote.gemini import Gemini
from uml_generator.llm_providers.remote.mistral import MistralAI
from uml_generator.llm_providers.remote.openai import OpenAI
from uml_generator.utils.chat_message import Message, msgs_to_str
from uml_generator.utils.config import save_config, settings
from uml_generator.utils.logger import init_logger


@dataclass(frozen=True)
class EvaluationFlags:
    syntax_check: bool
    graph_comparison: bool
    semantic_evaluation: bool
    embedding_matrix: bool
    text_code_embedding: bool
    graph_masking: bool


def run_evaluation() -> None:
    dir_path, _run_datetime, logger = _setup_run_dir()
    experiments = _load_experiments()

    flags = _get_flags()

    # Parent instance may load embedder for mask precompute (if enabled)
    parent_graph_similarity = GraphSimilarity(mask=flags.graph_masking) if flags.graph_comparison else None

    embedder = None
    if flags.embedding_matrix or flags.text_code_embedding:
        model_name = settings.get("Evaluation.components_diagrams_embedding_model")
        embedder = CodeEmbedding(model_name=model_name)

    data: dict[str, Any] = {"schema_version": "2.0", "results": []}
    experiments_by_date = _group_by_date(experiments)

    pending_graph_jobs = []
    datekey_to_group_entry: dict[str, dict[str, Any]] = {}

    total_mask_groups = sum(1 for _, group in experiments_by_date.items() if flags.graph_comparison and parent_graph_similarity is not None and flags.graph_masking and parent_graph_similarity.embedder is not None)
    mask_groups_done = 0

    if flags.semantic_evaluation:
        os.makedirs(dir_path / "prompts", exist_ok=True)
        llm = _get_llm()

    for i, (date, group) in enumerate(experiments_by_date.items()):
        # replace total_mask_groups with index of group
        logger.warning("Evaluating group: date=%s (%d/%d)", date, i + 1, len(experiments_by_date))

        date_key = str(date)

        group_entry: dict[str, Any] = {
            "experiment_date": date_key,
            "experiment_path": group[0].path,
            "experiments": [],
        }
        datekey_to_group_entry[date_key] = group_entry

        for experiment in group:
            logger.info(
                "Evaluating experiment: %s/%s, path=%s",
                experiment.date,
                experiment.reference_name,
                experiment.path,
            )

            exp_entry: dict[str, Any] = {
                "data_id": experiment.reference_name,
                "metrics": {},
                "checks": {},
            }

            if flags.syntax_check:
                logger.info("Starting the syntax check")
                ok, err = _syntax_check(logger, experiment)
                exp_entry["checks"]["syntax_correct"] = ok
                if ok:
                    logger.info("Syntax check passed")
                else:
                    logger.info("Syntax check failed: %s", err)
                    exp_entry["checks"]["syntax_error"] = err

            if flags.semantic_evaluation:
                exp_entry["metrics"]["llm_semantic_score"] = _llm_semantic_eval(logger, experiment, llm)
                if llm.last_prompt is not None:
                    with open(
                        dir_path / "prompts" / str(experiment.reference_name.replace("/", "_") + "_" + experiment.path.split("/")[-1] + ".txt"),
                        "x",
                        encoding="utf-8",
                        newline="\n",
                    ) as f:
                        f.write(llm.last_prompt)

            group_entry["experiments"].append(exp_entry)

        if embedder is not None and (flags.embedding_matrix or flags.text_code_embedding):
            group_entry["embedding_order"] = [exp.reference_name for exp in group]

        # ---- PRE-PARSE GRAPHS + PRECOMPUTE MASKS (parent process) ----
        if flags.graph_comparison and parent_graph_similarity is not None:
            n = len(group)
            names = [exp.reference_name for exp in group]

            gen_graphs: list[Graph | None] = [None] * n
            ref_graphs: list[Graph | None] = [None] * n

            for i, exp in enumerate(group):
                try:
                    gen_graphs[i] = parent_graph_similarity._parse_to_graph(exp.generated_diagram)
                except Exception as e:
                    logger.info(
                        "Failed to parse generated diagram (%s): %s",
                        exp.reference_name,
                        e,
                    )

                try:
                    ref_graphs[i] = parent_graph_similarity._parse_to_graph(exp.reference_diagram)
                except Exception as e:
                    logger.info(
                        "Failed to parse reference diagram (%s): %s",
                        exp.reference_name,
                        e,
                    )

            masks_by_pair: dict[tuple[int, int], torch.Tensor] = {}

            if flags.graph_masking and parent_graph_similarity.embedder is not None:
                logger.warning("Precomputing name masks for date=%s (n=%d)", date_key, n)

                for i in range(n):
                    B = ref_graphs[i]
                    A = gen_graphs[i]
                    if B is None or A is None:
                        continue

                    m = len(B.adjacency_matrix)
                    nA = len(A.adjacency_matrix)

                    mask = parent_graph_similarity.compute_mask(
                        first_graph=A,
                        second_graph=B,
                        m=m,
                        n=nA,
                    )

                    # IMPORTANT: force CPU tensor (safe for pickling)
                    masks_by_pair[(i, i)] = mask.detach().cpu().to(dtype=torch.float32)

                mask_groups_done += 1
                logger.warning(
                    "Graph mask groups computed: %d/%d (%.1f%%)",
                    mask_groups_done,
                    total_mask_groups,
                    100 * mask_groups_done / total_mask_groups if total_mask_groups else 100,
                )

            path = group[0].path
            pending_graph_jobs.append((date_key, path, names, gen_graphs, ref_graphs, masks_by_pair))

        if flags.embedding_matrix and embedder is not None:
            group_entry["embedding_matrix"] = _compute_similarity_matrix(
                logger=logger,
                label="embedding_matrix",
                date=date,
                compute=lambda: embedder.compute_diag_diag_embedding_matrix(group),
            )

        if flags.text_code_embedding and embedder is not None:
            group_entry["text_code_embedding_similarity"] = _compute_similarity_matrix(
                logger=logger,
                label="text_code_embedding_similarity",
                date=date,
                compute=lambda: embedder.computer_text_diagram_embedding(group),
            )

        data["results"].append(group_entry)

    # ---- PARALLEL GRAPH SIMILARITY (one group per process) ----
    if pending_graph_jobs:
        logger.warning(
            "Starting graph comparison for %d groups in parallel",
            len(pending_graph_jobs),
        )

        graph_results = Parallel(n_jobs=-1, prefer="processes", verbose=10)(
            delayed(_compute_group_graph_diagonal)(
                date_key,
                path,
                names,
                gen_graphs,
                ref_graphs,
                masks_by_pair,
                flags.graph_masking,
            )
            for (
                date_key,
                path,
                names,
                gen_graphs,
                ref_graphs,
                masks_by_pair,
            ) in pending_graph_jobs
        )

        for date_key, diagonal, error in graph_results:
            if error is not None:
                datekey_to_group_entry[date_key]["graph_error"] = error
            else:
                # Convert NaN → None for JSON safety
                diagonal_json = [None if (isinstance(v, float) and math.isnan(v)) else float(v) for v in diagonal]

                datekey_to_group_entry[date_key]["graph_greedy_matched_fraction_diagonal"] = diagonal_json

    out_path = dir_path / "evaluation_results.json"
    logger.warning("Saving evaluation results to %s", out_path)
    with open(out_path, "x") as f:
        json.dump(data, f, indent=2)


def _compute_group_graph_diagonal(
    date_key: str,
    path: str,
    names: list[str],
    gen_graphs: list[Graph | None],
    ref_graphs: list[Graph | None],
    masks_by_pair: dict[tuple[int, int], torch.Tensor],
    use_name_prior: bool,
):
    logger = logging.getLogger(__name__)
    # logger.warning(
    #    "Worker computing graph similarity diagonal: date=%s | n=%d",
    #    date_key,
    #    len(names),
    # )

    try:
        # Create a worker instance; it won't need embedder because masks are precomputed
        gs = GraphSimilarity()

        diagonal = gs.compute_similarity_from_parsed(
            date_key=date_key,
            path=path,
            names=names,
            gen_graphs=gen_graphs,
            ref_graphs=ref_graphs,
            use_name_prior=use_name_prior,
            masks_by_pair=masks_by_pair,
        )
        return date_key, diagonal, None
    except Exception as e:
        logger.exception("Worker failed for date=%s: %s", date_key, e)
        return date_key, None, str(e)


def precompute_group_masks(
    self,
    group: list[Any],
    ref_graphs: list[Graph | None],  # rows (B)
    gen_graphs: list[Graph | None],  # cols (A)
    use_name_prior: bool,
) -> dict[tuple[int, int], torch.Tensor]:
    if not use_name_prior or self.embedder is None:
        return {}

    n = len(group)
    masks: dict[tuple[int, int], torch.Tensor] = {}

    # NOTE: compute_mask is (first_graph=A, second_graph=B, m=B_nodes, n=A_nodes)
    for r in range(n):
        B = ref_graphs[r]
        if B is None:
            continue
        for c in range(n):
            A = gen_graphs[c]
            if A is None:
                continue
            m = len(B.adjacency_matrix)  # rows
            nA = len(A.adjacency_matrix)  # cols
            masks[(r, c)] = self.compute_mask(A, B, m=m, n=nA)  # CPU float32
    return masks


def _setup_run_dir() -> tuple[Path, str, logging.Logger]:
    run_type = settings.get("RUN.run_type", "evaluations")
    dir_path, run_datetime = init_logger(run_type=run_type, log_filename="uml_eval.log")

    logger = logging.getLogger(__name__)
    logger.info("Saving config in %s/evaluation_config.toml", dir_path)
    save_config(dir_path / "evaluation_config.toml")

    logger.info("Copying config folder to %s/configs", dir_path)
    shutil.copytree(Path("./resources/configs"), dir_path / "configs")
    return dir_path, run_datetime, logger


def _load_experiments() -> list:
    from_raw = settings.get("Evaluation.from_date")
    to_raw = settings.get("Evaluation.to_date")
    from_date = parse_timestamp(from_raw) if from_raw else None
    to_date = parse_timestamp(to_raw) if to_raw else None

    datasets = settings.get(
        "Evaluation.datasets_location",
        ["./resources/data/polimi_exams", "./resources/data/lissa"],
    )
    exp_loc = settings.get("Evaluation.experiments_location") or settings.get("Evaluation.experiments_root") or "./experiments/"

    return load_data_to_evaluate(datasets, exp_loc, from_date, to_date)


def _get_flags() -> EvaluationFlags:
    return EvaluationFlags(
        syntax_check=bool(settings.get("Evaluation.syntax_check")),
        graph_comparison=bool(settings.get("Evaluation.graph_comparison")),
        semantic_evaluation=bool(settings.get("Evaluation.semantic_evaluation")),
        embedding_matrix=bool(settings.get("Evaluation.embedding_matrix")),
        text_code_embedding=bool(settings.get("Evaluation.text_code_embedding_similarity")),
        graph_masking=bool(settings.get("Evaluation.graph_masking")),
    )


def _group_by_date(experiments: list) -> dict:
    grouped: dict = defaultdict(list)
    for exp in experiments:
        grouped[exp.date].append(exp)
    return grouped


def _parse_diagram(text: str) -> ComponentDiagram:
    cleaned = PlantUMLExtractor.extract(text)
    return Parser(text=cleaned).parse()


def _syntax_check(logger: logging.Logger, experiment: Any) -> tuple[bool, Optional[str]]:
    try:
        _parse_diagram(experiment.generated_diagram)
        return True, None
    except Exception as e:
        return False, str(e)


def _graph_compare(
    logger: logging.Logger,
    graph_similarity: GraphSimilarity,
    group: list[Any],
    use_mask: bool,
) -> Tuple[Optional[list[list[float]]], Optional[str]]:
    """
    Computes the greedy_matched_fraction matrix for an entire group.

    Returns:
        matrix (list[list[float]]) or None
        error message (str) or None
    """
    try:
        logger.info("Computing greedy matched fraction matrix (size=%d)", len(group))

        matrix = graph_similarity.compute_similarity(
            group,
            use_name_prior=use_mask,
        )

        if matrix is None:
            return None, "Graph comparison failed: similarity matrix is None"

        # Ensure JSON serializable (numpy -> python lists)
        if isinstance(matrix, np.ndarray):
            matrix = matrix.tolist()

        return matrix, None

    except Exception as e:
        logger.error("Graph comparison failed: %s", e)
        return None, str(e)


def _get_llm() -> LLMQuery:
    llm: LLMQuery
    model_host = settings.get("LLM.model_host")
    if model_host == "ollama":
        llm = OLLama()
    elif model_host == "local":
        llm = LocalModel()
    elif model_host == "llama_cpp":
        llm = LlamaCppModel()
    elif model_host == "gemini":
        llm = Gemini()
    elif model_host == "openai":
        llm = OpenAI()
    elif model_host == "mistralai":
        llm = MistralAI()
    else:
        raise ValueError(f"Unsupported model host: {model_host}")
    return llm


examples = load_chat_template_examples_jsonl(settings.get("Evaluation.semantic_evalutation_few_shot_file"))
with open(
    settings.get("Evaluation.semantic_evaluation_completion_template"),
    "r",
    encoding="utf-8",
) as f:
    completion_template = Template(f.read())


def _llm_semantic_eval(logger: logging.Logger, experiment: Any, llm: LLMQuery) -> Any:
    logger.info("Starting the LLM-based semantic evaluation")

    sem_eval_type = settings.get("Evaluation.semantic_evaluation_type")
    extrinsic: bool = sem_eval_type == "extrinsic"

    current_example = {
        "specification": experiment.reference_description,
        "candidate": experiment.generated_diagram,
        "reference": experiment.reference_diagram if extrinsic else None,
        "label": None,
    }
    examples_with_current = [*examples, current_example]

    is_llama_completion = settings.get("LLM.model_host") == "llama_cpp" and settings.get("LLM.LLamaCPPModel.mode") == "completion"
    # logger.info()

    if is_llama_completion:
        prompt_text = completion_template.render(
            examples=examples_with_current,
            extrinsic=extrinsic,
        )
        result = llm.send(prompt=[], raw_text=prompt_text)
    else:
        messages = Message.render_from_jinja(
            settings.get("Evaluation.semantic_evaluation_chat_template"),
            examples=examples_with_current,
            extrinsic=extrinsic,
        )
        # remove first element from messages if system message and set it manually
        llm.set_system_message(messages[0].content if messages and messages[0].role == "system" else "")
        result = llm.send(prompt=messages[1:] if messages and messages[0].role == "system" else messages)

    logger.info("LLM-based semantic evaluation completed")
    logger.warning("LLM response: %s", result)
    return result


def _compute_similarity_matrix(
    logger: logging.Logger,
    label: str,
    date: Any,
    compute,  # callable returning a numpy array (n x n)
) -> list[list[float]]:
    logger.info("Computing %s for date=%s", label, date)
    start = time.perf_counter()

    mat = compute()
    elapsed = time.perf_counter() - start

    logger.info("Computed %s shape=%s for date=%s", label, getattr(mat, "shape", None), date)
    logger.info("%s computation took %.2f seconds", label, elapsed)

    return mat.tolist()
