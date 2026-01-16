import json
import os
from datetime import datetime

from uml_generator import LocalModel, OLLama
from uml_generator.core.data_loader import load_data_to_evaluate, parse_rfc3339
from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_parser import ComponentDiagram, Parser
from uml_generator.llm_providers.llama_cpp_model import LlamaCppModel
from uml_generator.llm_providers.llm_query import LLMQuery
from uml_generator.utils.config import settings, save_config


def run_evaluation():
    from_date = (
        parse_rfc3339(settings.get("Evaluation.from_date"))
        if settings.get("Evaluation.from_date")
        else None
    )
    to_date = (
        parse_rfc3339(settings.get("Evaluation.to_date"))
        if settings.get("Evaluation.to_date")
        else None
    )
    experiments = load_data_to_evaluate(
        "./resources/datasets/", "./experiments/", from_date, to_date
    )

    run_start = datetime.now().astimezone().isoformat()
    dir_path = f"./evaluations/{run_start}/"
    os.makedirs(dir_path, exist_ok=True)
    save_config(dir_path + "evaluation_config.toml")

    data = {"schema_version": "1.0", "results": []}

    do_syntax = settings.get("Evaluation.syntax_check")
    do_graph = settings.get("Evaluation.graph_comparison")
    do_llm_eval = settings.get("Evaluation.semantic_evaluation")
    use_mask = settings.get("Evaluation.graph_masking")

    for experiment in experiments:
        result = {
            "experiment_id": experiment.reference_name,
            "metrics": {},
            "checks": {},
        }

        # Syntax check
        if do_syntax:
            try:
                Parser(text=experiment.generated_diagram).parse()
                result["checks"]["syntax_correct"] = True
            except Exception:
                result["checks"]["syntax_correct"] = False
                print(experiment.generated_diagram)
                # Could log the error message, when parser gets improved
                # result["checks"]["syntax_error"] = str(e)

        # Graph comparison
        if do_graph:
            try:
                generated: ComponentDiagram = Parser(
                    text=experiment.generated_diagram
                ).parse()
                reference: ComponentDiagram = Parser(
                    text=experiment.reference_diagram
                ).parse()

                similarity = GraphSimilarity(
                    generated.to_graph(), reference.to_graph()
                ).compute_similarity(mask=use_mask)

                result["metrics"]["graph_similarity"] = similarity
            except Exception as e:
                # Should hopefully not happen
                result["metrics"]["graph_similarity"] = None
                result["metrics"]["error"] = f"Graph comparison failed: {str(e)}"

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

            result["metrics"]["llm_semantic_score"] = llm.send(
                prompt=[], experiment=experiment, log=settings.get("LLM.log")
            )

        data["results"].append(result)

    with open(f"{dir_path}evaluation_results.json", "x") as f:
        json.dump(data, f, indent=2)
