"""Parser for PlantUML component diagrams.

This module provides a Parser class that reads PlantUML source text and extracts
components, interfaces, and their relations to build a ComponentDiagram.
"""

from typing import List, Optional

from uml_generator.evalutation.plantuml_parser import (
    Edge,
    Node,
    NodeType,
    ParserError,
    ParserErrorCode,
    RelationType,
)
from uml_generator.evalutation.plantuml_parser.graph import ComponentDiagram


class Parser:
    """A hand-written recursive descent parser for PlantUML component diagrams.

    Attributes:
        nodes (dict[str, Node]): A mapping of node identifiers to Node objects.
        edges (List[Edge]): A list of edges representing relations between nodes.
    """
    nodes: dict[str, Node] = {}
    edges: List[Edge] = []

    def __init__(self, path=None, text=None):
        """Initializes the parser with source content.

        Args:
            path (Optional[str]): Path to a file containing PlantUML code.
            text (Optional[str]): PlantUML source code as a string.

        Raises:
            ValueError: If neither path nor text is provided.
        """
        if text is not None:
            self.content = text
        elif path is not None:
            with open(path, "r", encoding="utf-8") as f:
                self.content = f.read()
        else:
            raise ValueError("Either 'path' or 'text' must be given.")

        self.index = 0
        self.nodes = {}
        self.edges = []

    # ---------- core cursor helpers ----------

    def eof(self) -> bool:
        """Checks if the parser has reached the end of the input.

        Returns:
            bool: True if the current index is at or beyond the end of the content.
        """
        return self.index >= len(self.content)

    def peek_n(self, n: int = 1) -> str:
        """Returns the next n characters without advancing the cursor.

        Args:
            n (int): The number of characters to peek. Defaults to 1.

        Returns:
            str: The substring of length n at the current cursor position.
        """
        return self.content[self.index : self.index + n]

    def consume_n(self, n: int = 1) -> str:
        """Consumes n characters and advances the cursor.

        Args:
            n (int): The number of characters to consume. Defaults to 1.

        Returns:
            str: The substring that was consumed.

        Raises:
            ParserError: If the end of the input is reached before n characters are consumed.
        """
        if self.index + n > len(self.content):
            self.raise_error(
                ParserErrorCode.UNEXPECTED_EOF,
                "Unexpected end of input while consuming characters.",
                expected=f"{n} character(s)",
                found="<EOF>",
            )
        old_index = self.index
        self.index += n
        return self.content[old_index : self.index]

    # ---------- error reporting helpers ----------

    def _line_col(self, idx: Optional[int] = None) -> tuple[int, int]:
        """Converts a character index to a 1-indexed line and column.

        Args:
            idx (Optional[int]): The index to convert. If None, uses the current parser index.

        Returns:
            tuple[int, int]: A tuple of (line, column).
        """
        if idx is None:
            idx = self.index
        line = self.content.count("\n", 0, idx) + 1
        last_nl = self.content.rfind("\n", 0, idx)
        col = idx - (last_nl + 1) + 1
        return line, col

    def _context_snippet(self, idx: Optional[int] = None, window: int = 60) -> str:
        """Generates a visual snippet of the code around an error location.

        Args:
            idx (Optional[int]): The index where the error occurred. If None, uses current index.
            window (int): The number of characters to look around the index. Defaults to 60.

        Returns:
            str: A formatted string showing the line of code and a caret pointing to the error.
        """
        if idx is None:
            idx = self.index

        # If we're at EOF, show the last line but no caret line.
        if idx >= len(self.content):
            lines = self.content.splitlines()
            if not lines:
                return ""
            last_line = (
                lines[-1] if lines[-1] != "" else (lines[-2] if len(lines) > 1 else "")
            )
            return f"  {last_line}"

        start = max(0, idx - window)
        end = min(len(self.content), idx + window)

        snippet = self.content[start:end]
        line_start = snippet.rfind("\n", 0, idx - start) + 1
        line_end = snippet.find("\n", idx - start)
        if line_end == -1:
            line_end = len(snippet)

        line_text = snippet[line_start:line_end]
        caret_pos = (idx - start) - line_start

        return f"  {line_text}\n  {' ' * max(0, caret_pos)}^"

    def raise_error(
        self,
        code: ParserErrorCode,
        message: str,
        *,
        expected: Optional[str] = None,
        found: Optional[str] = None,
        idx: Optional[int] = None,
    ):
        """Constructs and raises a ParserError with detailed context.

        Args:
            code (ParserErrorCode): The category of the parser error.
            message (str): A descriptive error message.
            expected (Optional[str]): The token or sequence that was expected.
            found (Optional[str]): The token or sequence that was actually found.
            idx (Optional[int]): The index where the error was detected. If None, uses current index.

        Raises:
            ParserError: An exception containing the error code, message, and source context.
        """
        if idx is None:
            idx = self.index
        line, col = self._line_col(idx)
        context = self._context_snippet(idx)
        raise ParserError(
            code=code,
            message=message,
            index=idx,
            line=line,
            col=col,
            expected=expected,
            found=found,
            context=context,
        )

    def raise_unexpected_token(self, *, expected: str):
        """Raises a ParserError when the parser encounters a token it did not expect.

        Args:
            expected (str): A description of the token(s) that were expected.

        Raises:
            ParserError: Specifically with ParserErrorCode.UNEXPECTED_TOKEN.
        """
        found = self.peek_n()
        found_display = found if found != "" else "<EOF>"
        self.raise_error(
            ParserErrorCode.UNEXPECTED_TOKEN,
            f"Unexpected {found_display!r}.",
            expected=expected,
            found=found_display,
        )

    # ---------- parsing helpers ----------

    def consume_whitespace(self):
        """Consumes all consecutive whitespace characters, including newlines.
        """
        while True:
            ch = self.peek_n()
            if ch and ch.isspace():
                self.consume_n()
            else:
                break

    def expect(
        self,
        expected: str,
        message: Optional[str] = None,
        *,
        code: ParserErrorCode = ParserErrorCode.EXPECTED_TOKEN,
    ):
        """Ensures the next characters match the expected string, otherwise raises an error.

        Args:
            expected (str): The exact string expected at the current cursor position.
            message (Optional[str]): An optional custom error message.
            code (ParserErrorCode): The error code to use if the expectation fails.

        Raises:
            ParserError: If the expected characters are not found.
        """
        got = self.peek_n(len(expected))
        if got != expected:
            found_display = got if got != "" else "<EOF>"
            msg = message or f"Expected {expected!r}."
            self.raise_error(code, msg, expected=expected, found=found_display)
        self.consume_n(len(expected))

    def parse_relation(self):
        """Parses a relation between two nodes.

        A relation consists of a source node (component or interface),
        an arrow, and a target node (component or interface).
        """
        if self.peek_n() == "[":
            from_name = self.parse_component()
        else:
            from_name = self.parse_interface(allow_arrow_after=True)

        relation_type = self.parse_arrow()

        if self.peek_n() == "[":
            to_name = self.parse_component()
        else:
            to_name = self.parse_interface(allow_arrow_after=False)

        self.edges.append(Edge(from_name, to_name, relation_type))
        self.consume_whitespace()

    def parse_arrow(self) -> RelationType:
        """Parses a PlantUML arrow and determines the relation type.

        Returns:
            RelationType: The type of relation (EXTENDS or IMPLEMENTS).

        Raises:
            ParserError: If the arrow syntax is invalid.
        """
        self.consume_whitespace()

        self.expect(
            "-",
            message="Missing '-' starting an arrow ('--' or '-(').",
            code=ParserErrorCode.MISSING_ARROW_START,
        )

        relation_type = RelationType.EXTENDS

        if self.peek_n() == "-":
            self.consume_n()

        if self.peek_n() == "(":
            self.consume_n()
            relation_type = RelationType.IMPLEMENTS

        self.consume_whitespace()
        return relation_type

    def parse_interface(self, *, allow_arrow_after: bool):
        """Parses an interface name from the source text.

        Args:
            allow_arrow_after (bool): If True, allows the interface name to be
                immediately followed by an arrow ('-').

        Returns:
            str: The parsed interface name.

        Raises:
            ParserError: If the interface name is missing or contains invalid characters.
        """
        interface_name = ""

        ch = self.peek_n()

        if ch == "" or ch.isspace() or ch in {"@", "]"}:
            found_display = "<EOF>" if ch == "" else ch
            self.raise_error(
                ParserErrorCode.MISSING_INTERFACE_NAME,
                "Missing interface name.",
                expected="interface name (letters/digits/underscore)",
                found=found_display,
            )

        while True:
            ch = self.peek_n()
            if ch and (ch.isalnum() or ch == "_"):
                interface_name += self.consume_n()
            else:
                break

        nxt = self.peek_n()

        valid_terminators = {"", "[", "@"}
        if allow_arrow_after:
            valid_terminators.add("-")

        if nxt != "" and (not nxt.isspace()) and (nxt not in valid_terminators):
            self.raise_error(
                ParserErrorCode.INVALID_INTERFACE_CHAR,
                "Invalid character in interface name.",
                expected="letters/digits/underscore only",
                found=nxt,
            )

        if interface_name not in self.nodes:
            self.nodes[interface_name] = Node(interface_name, NodeType.INTERFACE)

        return interface_name

    def parse_component(self):
        """Parses a component name enclosed in square brackets.

        Returns:
            str: The parsed component name.

        Raises:
            ParserError: If the component name is empty, unterminated, or missing brackets.
        """
        self.expect(
            "[",
            message="Missing '[' starting a component name.",
            code=ParserErrorCode.MISSING_COMPONENT_OPEN,
        )

        component_name = ""

        while True:
            ch = self.peek_n()
            if ch == "]":
                break
            if ch == "":
                self.raise_error(
                    ParserErrorCode.UNTERMINATED_COMPONENT,
                    "Unterminated component name.",
                    expected="']' to close component name",
                    found="<EOF>",
                )
            component_name += self.consume_n()

        if component_name.strip() == "":
            self.raise_error(
                ParserErrorCode.EMPTY_COMPONENT_NAME,
                "Component name cannot be empty.",
                expected="non-empty component name",
            )

        self.expect(
            "]",
            message="Missing ']' closing the component name.",
            code=ParserErrorCode.MISSING_COMPONENT_CLOSE,
        )

        if component_name not in self.nodes:
            self.nodes[component_name] = Node(component_name, NodeType.COMPONENT)

        return component_name

    def parse(self):
        """Parses the provided PlantUML content into a ComponentDiagram.

        Returns:
            ComponentDiagram: The resulting diagram object.

        Raises:
            ParserError: If the PlantUML code is malformed or missing required markers.
        """
        self.consume_whitespace()
        self.expect(
            "@startuml",
            message="Missing '@startuml' at beginning of code.",
            code=ParserErrorCode.MISSING_STARTUML,
        )
        self.consume_whitespace()

        while True:
            ch = self.peek_n()
            if ch == "[" or (ch and ch.isalnum()) or ch == "_":
                self.parse_relation()
            elif self.peek_n(len("@enduml")) == "@enduml":
                break
            elif ch == "":
                break
            else:
                self.raise_unexpected_token(
                    expected="relation start ('[' or interface name) or '@enduml'"
                )

        self.consume_whitespace()
        self.expect(
            "@enduml",
            message="Missing '@enduml' at end of code.",
            code=ParserErrorCode.MISSING_ENDUML,
        )

        return ComponentDiagram(self.nodes, self.edges)
