"""
Run embedding calibration.

This script executes the embedding calibration process by computing
the necessary calibration matrices.
"""
from uml_generator.presets.evaluation.embedding_calibration import (
    compute_embedding_calibration_matrices,
)


def main() -> None:
    """Runs the tool."""
    compute_embedding_calibration_matrices()


if __name__ == "__main__":
    main()
