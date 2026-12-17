"""Module for running LLM evaluation calibrations.

This script serves as the entry point for triggering the calibration process
for specific model hosts, specifically focusing on llama.cpp in the current configuration.
"""
from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations


def main() -> None:
    """Runs the tool."""
    run_llm_calibrations([ModelHost.LLAMACPP])


if __name__ == "__main__":
    main()
