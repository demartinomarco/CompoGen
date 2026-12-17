"""
Module to run ChatGPT experiments for UML generation.

This script loads environment variables and initiates remote experiments
using the OpenAI model host.
"""
from uml_generator.domains.models import ModelHost
from uml_generator.env import load_project_env
from uml_generator.presets.generation.remote_runner import run_remote_experiments


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_remote_experiments([ModelHost.OPENAI])


if __name__ == "__main__":
    main()
