"""
Script to run LLM evaluation calibration specifically for Gemini models.

This module initializes environment variables and triggers the calibration
process for the Gemini model host.
"""
from uml_generator.env import load_project_env
from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_llm_calibrations([ModelHost.GEMINI])


if __name__ == "__main__":
    main()
