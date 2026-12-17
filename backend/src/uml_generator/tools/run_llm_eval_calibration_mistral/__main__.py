"""
Module for running LLM evaluation calibration specifically for Mistral.

This script initializes the environment using dotenv and executes the
LLM calibration process for the Mistral model host.
"""
from uml_generator.env import load_project_env
from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_llm_calibrations([ModelHost.MISTRAL])


if __name__ == "__main__":
    main()
