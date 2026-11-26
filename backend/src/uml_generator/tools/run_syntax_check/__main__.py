"""
Run Syntax Check Tool.

This module serves as the entry point for the syntax check tool, which
executes the syntax verification process for UML generator presets.
"""
from uml_generator.presets.evaluation.syntax_check import run_syntax_check


def main() -> None:
    """Runs the tool."""
    run_syntax_check()


if __name__ == "__main__":
    main()
