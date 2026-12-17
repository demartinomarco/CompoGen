"""Module to run Mistral experiments.

This script loads environment variables and executes remote experiments
specifically for the Mistral model host.
"""
from uml_generator.domains.models import ModelHost
from uml_generator.env import load_project_env
from uml_generator.presets.generation.remote_runner import run_remote_experiments


def main() -> None:
    """Runs the tool."""
    load_project_env()
    run_remote_experiments([ModelHost.MISTRAL])


if __name__ == "__main__":
    main()
