"""
Module to run graph similarity evaluation.

This module serves as the entry point for executing the graph similarity
comparison between generated UML diagrams and ground truth.
"""
from uml_generator.presets.evaluation.graph_similarity import run_graph_similarity


def main() -> None:
    """Runs the tool."""
    run_graph_similarity()


if __name__ == "__main__":
    main()
