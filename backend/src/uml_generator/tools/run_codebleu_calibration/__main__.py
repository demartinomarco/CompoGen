"""Module to run the CodeBLEU calibration matrices computation.

This script invokes the `compute_codebleu_calibration_matrices` function to
calculate and store the calibration matrices used for CodeBLEU evaluation.
"""
from uml_generator.presets.evaluation.codebleu_calibration import compute_codebleu_calibration_matrices


def main() -> None:
    """Runs the tool."""
    compute_codebleu_calibration_matrices()


if __name__ == "__main__":
    main()
