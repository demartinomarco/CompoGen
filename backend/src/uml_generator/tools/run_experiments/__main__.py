"""
Module for running Llama-cpp experiments.

This module serves as the entry point for executing the llama-cpp experiment
suite, orchestrating the generation and evaluation process.
"""
from uml_generator.presets.generation.llama_cpp import run_llama_cpp_experiments


def main() -> None:
    """Runs the tool."""
    run_llama_cpp_experiments()


if __name__ == "__main__":
    main()
