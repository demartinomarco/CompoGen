"""
Entry point for running the graph similarity calibration mask computation.

This module invokes the graph similarity calibration mask computation logic,
which is used to calibrate similarity metrics for UML graph evaluations.
"""
from uml_generator.presets.evaluation.graph_similarity_calibration_mask import (
    compute_graph_similarity_calibration_masks,
)


def main() -> None:
    """Runs the tool."""
    compute_graph_similarity_calibration_masks()


if __name__ == "__main__":
    main()
