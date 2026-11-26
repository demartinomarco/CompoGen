"""
Module for running the CodeBLEU computation for the UML generator evaluation.

This module serves as the entry point for executing the CodeBLEU matrix computations,
which are used to evaluate the quality of generated UML diagrams against a reference set.
"""
from uml_generator.presets.evaluation.code_bleu_matrix import compute_codebleu_matrices


def main() -> None:
    """Runs the tool."""
    compute_codebleu_matrices()


if __name__ == "__main__":
    main()
