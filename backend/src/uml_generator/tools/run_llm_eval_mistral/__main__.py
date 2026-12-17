"""
Module for running LLM evaluations using the Mistral model.

This module serves as the entry point for executing LLM-based evaluations
specifically targeted at the Mistral model host, using a predefined
set of reference indexes.
"""
from uml_generator.env import load_project_env
from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_llm_evaluations(model_hosts=[ModelHost.MISTRAL], base_reference_indexes=[0])


if __name__ == "__main__":
    main()
