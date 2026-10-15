"""Module for extracting PlantUML diagrams from raw text output.

This module provides utilities to identify and isolate PlantUML diagram blocks
(delimited by @startuml and @enduml) from strings, typically produced by LLMs.
"""

class PlantUMLExtractor:
    """
    Extracts PlantUML diagrams from raw LLM output.

    - extract(): preserves existing behavior, returning the first diagram-like block.
    - extract_all(): returns all diagram-like blocks.
    - extract_last(): returns the last complete diagram if possible, otherwise the last partial one.
    """

    START_TOKEN = "@startuml"
    END_TOKEN = "@enduml"

    @staticmethod
    def extract(text: str) -> str:
        """Extracts the first PlantUML diagram block from the text.

        If no start token is found, returns the stripped original text.
        If a start token is found but no end token exists, returns everything
        from the start token to the end of the text.

        Args:
            text: The raw text to extract from.

        Returns:
            The extracted PlantUML diagram block or the stripped original text.
        """
        if not text:
            return text

        start_idx = text.lower().find(PlantUMLExtractor.START_TOKEN)
        if start_idx == -1:
            return text.strip()

        trimmed = text[start_idx:]

        end_idx = trimmed.lower().find(PlantUMLExtractor.END_TOKEN)
        if end_idx == -1:
            return trimmed.strip()

        # Include the full "@enduml"
        end_idx += len(PlantUMLExtractor.END_TOKEN)
        return trimmed[:end_idx].strip()

    @staticmethod
    def extract_all(
        text: str | None,
        *,
        include_partial: bool = True,
    ) -> list[str]:
        """Extracts all PlantUML diagram blocks from the text.

        Args:
            text: The raw text to extract from.
            include_partial: Whether to include blocks that have a start token
                but are missing an end token.

        Returns:
            A list of extracted PlantUML diagram blocks.
        """
        if not text:
            return []

        candidates: list[str] = []
        lower = text.lower()
        cursor = 0

        while True:
            start_idx = lower.find(PlantUMLExtractor.START_TOKEN, cursor)
            if start_idx == -1:
                break

            end_idx = lower.find(
                PlantUMLExtractor.END_TOKEN,
                start_idx + len(PlantUMLExtractor.START_TOKEN),
            )

            if end_idx == -1:
                if include_partial:
                    candidate = text[start_idx:].strip()
                    if candidate:
                        candidates.append(candidate)
                break

            end_idx += len(PlantUMLExtractor.END_TOKEN)
            candidate = text[start_idx:end_idx].strip()
            if candidate:
                candidates.append(candidate)

            cursor = end_idx

        return candidates

    @staticmethod
    def is_complete(diagram: str | None) -> bool:
        """Checks if a diagram block contains both start and end tokens.

        Args:
            diagram: The diagram string to validate.

        Returns:
            True if the diagram contains both @startuml and @enduml, False otherwise.
        """
        if not diagram:
            return False

        lower = diagram.lower()
        return (
            PlantUMLExtractor.START_TOKEN in lower
            and PlantUMLExtractor.END_TOKEN in lower
        )

    @staticmethod
    def extract_last(
        text: str | None,
        *,
        prefer_complete: bool = True,
    ) -> str | None:
        """Extracts the last PlantUML diagram block from the text.

        Args:
            text: The raw text to extract from.
            prefer_complete: If True, searches backward for the last complete
                diagram. If False or no complete diagram is found, returns the
                last available block (which may be partial).

        Returns:
            The last identified PlantUML diagram block, or None if none were found.
        """
        candidates = PlantUMLExtractor.extract_all(
            text,
            include_partial=True,
        )

        if not candidates:
            return None

        if prefer_complete:
            for candidate in reversed(candidates):
                if PlantUMLExtractor.is_complete(candidate):
                    return candidate

        return candidates[-1]
