"""Module for running the graph similarity mask computation.

This script serves as the entry point for the `run_graph_similarity_mask` tool,
triggering the computation of graph similarity masks as defined in the
evaluation presets.
"""
from uml_generator.presets.evaluation.graph_similarity_mask import (
    compute_graph_similarity_masks,
)


def main() -> None:
    """Runs the tool."""
    compute_graph_similarity_masks()


if __name__ == "__main__":
    main()
