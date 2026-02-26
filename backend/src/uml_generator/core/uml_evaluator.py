import json
import logging
import shutil
import time
from collections import defaultdict
from dataclasses import dataclass
from math import isnan
from pathlib import Path
from typing import Any, Optional

from jinja2 import Template

from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import (
    load_chat_template_examples_jsonl,
    load_data_to_evaluate,
    parse_timestamp,
)
from uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import ComponentDiagram, Parser
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.llm_providers.remote.mistral import MistralAI
from uml_generator.utils.chat_message import Message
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
    graph_similarity = GraphSimilarity() if flags.graph_comparison else None

    embedder = None
    if flags.embedding_matrix or flags.text_code_embedding:
        model_name = settings.get("Evaluation.components_diagrams_embedding_model")
        embedder = CodeEmbedding(model_name=model_name)

    data: dict[str, Any] = {"schema_version": "2.0", "results": []}
    experiments_by_date = _group_by_date(experiments)

    for date, group in experiments_by_date.items():
        logger.info("Evaluating group: date=%s | experiments=%d", date, len(group))

        group_entry: dict[str, Any] = {
            "experiment_date": str(date),
            "experiments": [],
        }

        for experiment in group:
            logger.info(
                "Evaluating experiment: %s/%s",
                experiment.date,
                experiment.reference_name,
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
                    logger.warning("Syntax check failed: %s", err)
                    exp_entry["checks"]["syntax_error"] = err

            if flags.graph_comparison and graph_similarity is not None:
                logger.info("Starting the graph comparison")
                metrics, error = _graph_compare(
                    logger=logger,
                    graph_similarity=graph_similarity,
                    experiment=experiment,
                    use_mask=flags.graph_masking,
                )
                exp_entry["metrics"]["graph_similarity"] = metrics
                if error:
                    exp_entry["metrics"]["error"] = error

            if flags.semantic_evaluation:
                exp_entry["metrics"]["llm_semantic_score"] = _llm_semantic_eval(
                    logger, experiment
                )

            group_entry["experiments"].append(exp_entry)

        if embedder is not None and (
            flags.embedding_matrix or flags.text_code_embedding
        ):
            order = [exp.reference_name for exp in group]
            group_entry["embedding_order"] = order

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

    out_path = dir_path / "evaluation_results.json"
    logger.info("Saving evaluation results to %s", out_path)
    with open(out_path, "x") as f:
        json.dump(data, f, indent=2)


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

    datasets = settings.get("Evaluation.datasets_location", "./resources/datasets/")
    exp_loc = (
        settings.get("Evaluation.experiments_location")
        or settings.get("Evaluation.experiments_root")
        or "./experiments/"
    )

    return load_data_to_evaluate(datasets, exp_loc, from_date, to_date)


def _get_flags() -> EvaluationFlags:
    return EvaluationFlags(
        syntax_check=bool(settings.get("Evaluation.syntax_check")),
        graph_comparison=bool(settings.get("Evaluation.graph_comparison")),
        semantic_evaluation=bool(settings.get("Evaluation.semantic_evaluation")),
        embedding_matrix=bool(settings.get("Evaluation.embedding_matrix")),
        text_code_embedding=bool(
            settings.get("Evaluation.text_code_embedding_similarity")
        ),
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


def _syntax_check(
    logger: logging.Logger, experiment: Any
) -> tuple[bool, Optional[str]]:
    try:
        _parse_diagram(experiment.generated_diagram)
        return True, None
    except Exception as e:
        return False, str(e)


def _graph_compare(
    logger: logging.Logger,
    graph_similarity: GraphSimilarity,
    experiment: Any,
    use_mask: bool,
) -> tuple[Optional[dict], Optional[str]]:
    try:
        generated = _parse_diagram(experiment.generated_diagram)
        reference = _parse_diagram(experiment.reference_diagram)

        similarity = graph_similarity.compute_similarity(
            generated.to_graph(),
            reference.to_graph(),
            use_name_prior=use_mask,
        )

        proj_sim = similarity.proj_matrix_sim
        return (
            {
                "projection_matrix_similarity": proj_sim
                if not isnan(proj_sim)
                else "Error: Tried to divide by 0",
                "greedy_matched_fraction": similarity.greedy_matched_frac,
                "hungarian_matched_fraction": similarity.hungarian_matched_frac,
            },
            None,
        )
    except Exception as e:
        logger.error("Graph comparison failed: %s", e)
        return None, str(e)


def _get_llm() -> LLMQuery:
    model_host = settings.get("LLM.model_host")
    if model_host == "ollama":
        return OLLama()
    if model_host == "local":
        return LocalModel()
    if model_host == "llama_cpp":
        return LlamaCppModel()
    raise ValueError(f"Unsupported model host: {model_host}")


examples = load_chat_template_examples_jsonl(
    settings.get("Evaluation.semantic_evalutation_few_shot_file")
)
with open(
    settings.get("Evaluation.semantic_evaluation_completion_template"),
    "r",
    encoding="utf-8",
) as f:
    completion_template = Template(f.read())
sem_eval_type = settings.get("Evaluation.semantic_evaluation_type")


def _llm_semantic_eval(logger: logging.Logger, experiment: Any) -> Any:
    llm = _get_llm()
    logger.info("Starting the LLM-based semantic evaluation")

    extrinsic = sem_eval_type == "extrinsic"

    current_example = {
        "specification": experiment.specification,
        "candidate": experiment.generated_diagram,
        "reference": experiment.reference_diagram if extrinsic else None,
        "label": None,
    }
    examples_with_current = [*examples, current_example]

    is_llama_completion = (
        settings.get("LLM.model_host") == "llama_cpp"
        and settings.get("LLM.LLamaCPPModel.mode") == "completion"
    )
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
        llm.set_system_message(
            messages[0].content if messages and messages[0].role == "system" else ""
        )
        result = llm.send(
            prompt=messages[1:]
            if messages and messages[0].role == "system"
            else messages
        )

    logger.info("LLM-based semantic evaluation completed")
    logger.info("LLM response: %s", result)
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

    logger.info(
        "Computed %s shape=%s for date=%s", label, getattr(mat, "shape", None), date
    )
    logger.info("%s computation took %.2f seconds", label, elapsed)

    return mat.tolist()
