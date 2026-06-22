import re


class PlantUMLExtractor:
    """
    Extracts PlantUML diagrams from raw LLM output.

    - extract(): preserves existing behavior, returning the first diagram-like block.
    - extract_all(): returns all diagram-like blocks.
    - extract_last(): returns the last complete diagram if possible, otherwise the last partial one.
    """

    START_TOKEN = "@startuml"
    END_TOKEN = "@enduml"

    @classmethod
    def extract(cls, text: str) -> str:
        if not text:
            return text

        start_idx = text.lower().find(cls.START_TOKEN)
        if start_idx == -1:
            return text.strip()

        trimmed = text[start_idx:]

        end_idx = trimmed.lower().find(cls.END_TOKEN)
        if end_idx == -1:
            return trimmed.strip()

        end_idx += len(PlantUMLExtractor.END_TOKEN)
        return trimmed[:end_idx].strip()

    @staticmethod
    def extract_all(
        text: str | None,
        *,
        include_partial: bool = True,
    ) -> list[str]:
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