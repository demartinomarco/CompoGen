from __future__ import annotations

"""Module for evaluating PlantUML component diagrams using CodeBLEU.

This module provides a mechanism to quantify the similarity between a generated
PlantUML diagram and a reference diagram by transpiling the diagram structure
into synthetic Python code, which is then compared using the CodeBLEU metric.
"""

import keyword
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Final

from codebleu import calc_codebleu

from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor


@dataclass(frozen=True)
class CodeBLEUDiagramEvaluator:
    """Evaluates similarity between two PlantUML component diagrams using CodeBLEU.

    Attributes:
        weights: A tuple of four floats representing the weights for the CodeBLEU
            components (weighted BLEU, weighted weighted-n-gram, weighted syntax,
            and weighted data flow).
    """

    weights: tuple[float, float, float, float] = (0.25, 0.25, 0.25, 0.25)

    _RELATION_PATTERN: Final[re.Pattern[str]] = re.compile(
        r"""
        (?:
            \[(?P<src_component>[^\]]+)\]
            \s*
            (?P<arrow_a>--\(|--|\-\()
            \s*
            (?P<dst_interface>[A-Za-z_][A-Za-z0-9_]*)
        )
        |
        (?:
            (?P<src_interface>[A-Za-z_][A-Za-z0-9_]*)
            \s*
            (?P<arrow_b>--\(|--|\-\()
            \s*
            \[(?P<dst_component>[^\]]+)\]
        )
        """,
        re.VERBOSE,
    )

    def evaluate(
        self,
        generated_diagram: str,
        reference_diagram: str,
    ) -> float | None:
        """Compare a generated PlantUML diagram against a reference PlantUML diagram.

        Args:
            generated_diagram: Candidate/generated PlantUML diagram as a string.
            reference_diagram: Ground-truth/reference PlantUML diagram as a string.

        Returns:
            CodeBLEU score in [0.0, 1.0], or None if either diagram is invalid.
        """
        generated_code = self._to_python_code_or_none(generated_diagram)
        reference_code = self._to_python_code_or_none(reference_diagram)

        if generated_code is None or reference_code is None:
            print("Something is none")
            return None

        try:
            result = calc_codebleu(
                references=[reference_code],
                predictions=[generated_code],
                lang="python",
                weights=self.weights,
            )
            print(float(result["codebleu"]))
            return float(result["codebleu"])
        except Exception:
            return None

    def _to_python_code_or_none(self, diagram: str) -> str | None:
        """Attempt to transpile a PlantUML diagram to Python code.

        Args:
            diagram: The PlantUML diagram string to transpile.

        Returns:
            The transpiled Python code if successful and non-empty; otherwise None.
        """
        try:
            code = self._transpile_plantuml_to_python(diagram)
        except Exception:
            return None

        if not code.strip():
            return None

        return code

    def _transpile_plantuml_to_python(self, diagram: str) -> str:
        """Transpile PlantUML component diagram relations into synthetic Python classes.

        The resulting Python code represents components as classes and interfaces
        as methods, allowing CodeBLEU to analyze the structural similarity.

        Args:
            diagram: The PlantUML diagram string.

        Returns:
            A string containing synthetic Python code.

        Raises:
            ValueError: If the diagram is missing start/end tags or contains no
                supported relations.
        """
        diagram = PlantUMLExtractor.extract(diagram)

        if "@startuml" not in diagram.lower() or "@enduml" not in diagram.lower():
            raise ValueError("Invalid PlantUML diagram: missing @startuml or @enduml.")

        component_methods: dict[str, set[tuple[str, str]]] = defaultdict(set)

        for match in self._RELATION_PATTERN.finditer(diagram):
            if match.group("src_component") is not None:
                component = match.group("src_component")
                interface = match.group("dst_interface")
                arrow = match.group("arrow_a")
            else:
                component = match.group("dst_component")
                interface = match.group("src_interface")
                arrow = match.group("arrow_b")

            component_name = self._to_python_identifier(component)
            interface_name = self._to_python_identifier(interface)

            relation = "requires" if arrow in {"--(", "-("} else "provides"
            component_methods[component_name].add((interface_name, relation))

        if not component_methods:
            raise ValueError("Invalid PlantUML diagram: no supported relations found.")

        lines: list[str] = []

        for component_name in sorted(component_methods):
            lines.append(f"class {component_name}:")
            relations = sorted(component_methods[component_name])

            for interface_name, relation in relations:
                lines.append(f"    def {interface_name}(self):")
                lines.append(f"        return {relation!r}")

            lines.append("")

        return "\n".join(lines).strip() + "\n"

    @staticmethod
    def _to_python_identifier(value: str) -> str:
        """Sanitize a string to be used as a valid Python identifier.

        Args:
            value: The raw string to sanitize.

        Returns:
            A sanitized string that is a valid Python identifier.
        """
        identifier = re.sub(r"\W+", "_", value.strip())
        identifier = identifier.strip("_")

        if not identifier:
            identifier = "unnamed"

        if identifier[0].isdigit():
            identifier = f"_{identifier}"

        if keyword.iskeyword(identifier):
            identifier = f"{identifier}_"

        return identifier
