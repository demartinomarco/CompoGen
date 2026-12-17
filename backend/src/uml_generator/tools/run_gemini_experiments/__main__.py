"""Module for running Gemini experiments.

This module loads environment variables and executes remote experiments specifically
for the Gemini model host.
"""
from uml_generator.domains.models import ModelHost
from uml_generator.env import load_project_env
from uml_generator.presets.generation.remote_runner import run_remote_experiments


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_remote_experiments([ModelHost.GEMINI])


if __name__ == "__main__":
    main()
