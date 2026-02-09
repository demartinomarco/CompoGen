import json
import logging
from collections import defaultdict
from math import isnan
from pathlib import Path
import shutil

import numpy as np

from src.uml_generator.evalutation.code_embedding import CodeEmbedding
from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import load_data_to_evaluate, parse_timestamp
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_parser import ComponentDiagram, Parser
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.config import save_config, settings
from uml_generator.utils.logger import init_logger


def run_evaluation():
    dir_path, datetime = init_logger(
        run_type="evaluations",
        log_filename="uml_eval.log",
    )

    logger = logging.getLogger(__name__)
    logger.info(f"Saving config in {dir_path}/evaluation_config.toml")
    save_config(dir_path / "evaluation_config.toml")

    logger.info(f"Copying config folder to {dir_path}/configs")
    shutil.copytree(Path("./resources/configs"), dir_path / "configs")
    
    from_date = parse_timestamp(settings.get("Evaluation.from_date")) if settings.get("Evaluation.from_date") else None
    to_date = parse_timestamp(settings.get("Evaluation.to_date")) if settings.get("Evaluation.to_date") else None
    experiments = load_data_to_evaluate("./resources/datasets/", "./experiments/", from_date, to_date)

    data = {"schema_version": "2.0", "results": []}

    do_syntax = settings.get("Evaluation.syntax_check")
    do_graph = settings.get("Evaluation.graph_comparison")
    do_llm_eval = settings.get("Evaluation.semantic_evaluation")
    do_embedding_matrix = settings.get("Evaluation.embedding_matrix")
    use_mask = settings.get("Evaluation.graph_masking")

    graph_similarity = GraphSimilarity() if do_graph else None

    # Group by datetime
    experiments_by_date = defaultdict(list)
    for exp in experiments:
        experiments_by_date[exp.date].append(exp)

    embedder_model = settings.get("Evaluation.components_diagrams_embedding_model")
    embedder = CodeEmbedding(model_name=embedder_model) if do_embedding_matrix else None

    for date, group in experiments_by_date.items():
        logger.info("Evaluating group: date=%s | experiments=%d", date, len(group))

        group_entry = {
            "experiment_date": str(date),
            "experiments": [],
        }

        # per-experiment (folder) evaluation
        for experiment in group:
            logger.info(f"Evaluating experiment: {experiment.date}/{experiment.reference_name}")

            exp_entry = {
                "data_id": experiment.reference_name,  # e.g. polimi/20220214
                "metrics": {},
                "checks": {},
            }

            # Syntax check
            if do_syntax:
                logger.info("Starting the syntax check")
                try:
                    Parser(text=experiment.generated_diagram).parse()
                    exp_entry["checks"]["syntax_correct"] = True
                    logger.info("Syntax check passed")
                except Exception as e:
                    exp_entry["checks"]["syntax_correct"] = False
                    logger.warning(f"Syntax check failed: {str(e)}")

            # Graph comparison
            if do_graph:
                logger.info("Starting the graph comparison")
                try:
                    generated: ComponentDiagram = Parser(text=experiment.generated_diagram).parse()
                    reference: ComponentDiagram = Parser(text=experiment.reference_diagram).parse()

                    similarity = graph_similarity.compute_similarity(
                        generated.to_graph(), reference.to_graph(), use_name_prior=use_mask
                    )
                    graph_simil = exp_entry["metrics"].setdefault("graph_similarity", {})
                    graph_simil["projection_matrix_similarity"] = (
                        similarity.proj_matrix_sim
                        if not isnan(similarity.proj_matrix_sim)
                        else "Error: Tried to divide by 0"
                    )
                    graph_simil["greedy_matched_fraction"] = similarity.greedy_matched_frac
                    graph_simil["hungarian_matched_fraction"] = similarity.hungarian_matched_frac
                except Exception as e:
                    exp_entry["metrics"]["graph_similarity"] = None
                    exp_entry["metrics"]["error"] = f"Graph comparison failed: {str(e)}"
                    logger.exception("Graph comparison failed: %s", e)

            # LLM evaluation
            if do_llm_eval:
                model_host = settings.get("LLM.model_host")
                if model_host == "ollama":
                    llm: LLMQuery = OLLama()
                elif model_host == "local":
                    llm = LocalModel()
                elif model_host == "llama_cpp":
                    llm = LlamaCppModel()
                else:
                    raise ValueError(f"Unsupported model host: {model_host}")

                logger.info("Starting the LLM-based semantic evaluation")
                exp_entry["metrics"]["llm_semantic_score"] = llm.send(
                    prompt=[], experiment=experiment, log=settings.get("LLM.log")
                )
                logger.info("LLM-based semantic evaluation completed")

            group_entry["experiments"].append(exp_entry)

        # Rows = reference diagrams
        # Cols = generated diagrams
        if do_embedding_matrix:
            logger.info("Computing embedding matrix for date=%s", date)
            n = len(group)
            embedding_matrix = np.zeros((n, n), dtype=float)

            for i, exp_i in enumerate(group):
                for j, exp_j in enumerate(group):
                    embedding_matrix[i, j] = embedder.similarity(
                        exp_i.reference_diagram,
                        exp_j.generated_diagram,
                    )

            group_entry["embedding_matrix"] = embedding_matrix.tolist()
            group_entry["embedding_order"] = [exp.reference_name for exp in group]

            logger.info("Computed embedding matrix shape=%s for date=%s", embedding_matrix.shape, date)

        data["results"].append(group_entry)

    logger.info(f"Saving evaluation results to {dir_path}/evaluation_results.json")
    with open(dir_path / "evaluation_results.json", "x") as f:
        json.dump(data, f, indent=2)
