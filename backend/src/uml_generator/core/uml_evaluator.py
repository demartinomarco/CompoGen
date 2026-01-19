import json
import logging

from uml_generator.utils.logger import init_logger


from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import load_data_to_evaluate, parse_timestamp
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_parser import ComponentDiagram, Parser
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.config import settings, save_config


def run_evaluation():
    dir_path, datetime = init_logger(
        run_type="evaluations",
        log_filename="uml_eval.log",
    )

    logger = logging.getLogger(__name__)
    logger.info(f"Saving confing in {dir_path} evaluation_config.toml")
    save_config(dir_path / "evaluation_config.toml")

    from_date = (
        parse_timestamp(settings.get("Evaluation.from_date"))
        if settings.get("Evaluation.from_date")
        else None
    )
    to_date = (
        parse_timestamp(settings.get("Evaluation.to_date"))
        if settings.get("Evaluation.to_date")
        else None
    )
    experiments = load_data_to_evaluate(
        "./resources/datasets/", "./experiments/", from_date, to_date
    )


    data = {"schema_version": "1.0", "results": []}

    do_syntax = settings.get("Evaluation.syntax_check")
    do_graph = settings.get("Evaluation.graph_comparison")
    do_llm_eval = settings.get("Evaluation.semantic_evaluation")
    use_mask = settings.get("Evaluation.graph_masking")

    for experiment in experiments:
        logger.info(f"Evaluating experiment: {datetime}/{experiment.reference_name}")
        result = {
            "experiment_id": f"{datetime}/{experiment.reference_name}",
            "metrics": {},
            "checks": {},
        }

        # Syntax check
        if do_syntax:
            logger.info("Starting the syntax check")
            try:
                Parser(text=experiment.generated_diagram).parse()
                result["checks"]["syntax_correct"] = True
                logger.info("Syntax check passed")
            except Exception as e:
                result["checks"]["syntax_correct"] = False
                logger.warning(f"Syntax check failed: {str(e)}")
                # Could log the error message, when parser gets improved
                # result["checks"]["syntax_error"] = str(e)

        # Graph comparison
        if do_graph:
            logger.info("Starting the graph comparison")
            try:
                generated: ComponentDiagram = Parser(
                    text=experiment.generated_diagram
                ).parse()
                reference: ComponentDiagram = Parser(
                    text=experiment.reference_diagram
                ).parse()

                similarity = GraphSimilarity(
                    generated.to_graph(), reference.to_graph()
                ).compute_similarity(use_name_prior=use_mask)

                result["metrics"]["graph_similarity"] = similarity
            except Exception as e:
                # Should hopefully not happen
                result["metrics"]["graph_similarity"] = None
                result["metrics"]["error"] = f"Graph comparison failed: {str(e)}"
                logger.warning(f"Graph comparison failed: {str(e)}")

        if do_llm_eval:
            llm: LLMQuery
            model_host = settings.get("LLM.model_host")
            if model_host == "ollama":
                llm = OLLama()
            elif model_host == "local":
                llm = LocalModel()
            elif model_host == "llama_cpp":
                llm = LlamaCppModel()
            else:
                raise ValueError(f"Unsupported model host: {model_host}")

            logger.info("Starting the LLM-based semantic evaluation")
            result["metrics"]["llm_semantic_score"] = llm.send(
                prompt=[], experiment=experiment, log=settings.get("LLM.log")
            )
            logger.info("LLM-based semantic evaluation completed")

        data["results"].append(result)

    logger.info("Saving evaluation results to {dir_path} evaluation_results.json")
    with open(dir_path / "evaluation_results.json", "x") as f:
        json.dump(data, f, indent=2)
