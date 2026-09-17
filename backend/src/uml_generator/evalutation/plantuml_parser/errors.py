"""Error definitions for the PlantUML parser.

This module defines the error codes and the main exception class used during the
parsing of PlantUML diagrams.
"""
from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional


class ParserErrorCode(Enum):
    """Error codes representing specific parsing failures in PlantUML source.
    """
    # Structural markers
    MISSING_STARTUML = auto()
    MISSING_ENDUML = auto()

    # Generic expectations / tokens
    EXPECTED_TOKEN = auto()  # generic "expected X"
    UNEXPECTED_TOKEN = auto()  # token cannot start/continue a valid construct
    UNEXPECTED_EOF = auto()  # ran out of input unexpectedly

    # Relation / arrow
    MISSING_ARROW_START = auto()  # missing '-' starting an arrow

    # Interfaces
    MISSING_INTERFACE_NAME = auto()
    INVALID_INTERFACE_CHAR = auto()

    # Components
    MISSING_COMPONENT_OPEN = auto()  # missing '['
    MISSING_COMPONENT_CLOSE = auto()  # missing ']'
    UNTERMINATED_COMPONENT = auto()  # EOF before ']'
    EMPTY_COMPONENT_NAME = auto()


@dataclass
class ParserError(Exception):
    """Exception raised when the PlantUML parser encounters a syntax error.

    Attributes:
        code (ParserErrorCode): The specific error code.
        message (str): Human-readable description of the error.
        index (int): Absolute character position in the source.
        line (int): Line number (1-indexed) where the error occurred.
        col (int): Column number (1-indexed) where the error occurred.
        expected (Optional[str]): The token or character that was expected.
        found (Optional[str]): The token or character that was actually found.
        context (Optional[str]): A snippet of the source code for debugging.
    """
    code: ParserErrorCode
    message: str
    index: int
    line: int
    col: int
    expected: Optional[str] = None
    found: Optional[str] = None
    context: Optional[str] = None  # pretty snippet

    def __str__(self) -> str:
        """Return a formatted string representation of the parser error.

        Returns:
            str: The formatted error message including location and context.
        """
        base = f"[{self.code.name}] {self.message} (line {self.line}, col {self.col})"
        if self.expected is not None:
            base += f"\n  expected: {self.expected!r}"
        if self.found is not None:
            base += f"\n  found:    {self.found!r}"
        if self.context:
            base += f"\n{self.context}"
        return base
