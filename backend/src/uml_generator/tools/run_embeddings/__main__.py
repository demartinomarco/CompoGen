"""Module for running the embedding matrix computation.

This tool serves as the entry point for generating embedding matrices used in 
the UML generator's evaluation presets.
"""
from uml_generator.presets.evaluation.embedding_matrix import compute_embedding_matrices


def main() -> None:
    """Runs the tool."""
    compute_embedding_matrices()


if __name__ == "__main__":
    main()
