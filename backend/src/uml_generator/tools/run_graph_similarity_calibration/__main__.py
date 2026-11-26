"""Module to run graph similarity calibration.

This script provides the entry point for executing the graph similarity calibration
process, which computes the necessary matrices for evaluating UML diagram similarity.
"""
from uml_generator.presets.evaluation.graph_similarity_calibration import compute_graph_similarity_calibration_matrices


def main() -> None:
    """Runs the tool."""
    compute_graph_similarity_calibration_matrices()


if __name__ == "__main__":
    main()
