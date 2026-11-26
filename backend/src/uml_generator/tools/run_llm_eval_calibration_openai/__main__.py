"""
Module for running LLM evaluation calibration using OpenAI models.

This script loads environment variables and initiates the calibration process
for OpenAI model hosts.
"""
from uml_generator.env import load_project_env
from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_llm_calibrations([ModelHost.OPENAI])


if __name__ == "__main__":
    main()
