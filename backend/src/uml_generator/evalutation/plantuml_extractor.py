import re


class PlantUMLExtractor:
    """
    Extracts a PlantUML diagram from raw LLM output.

    - Starts at the first occurrence of '@startuml'
    - Ends at the first occurrence of '@enduml' AFTER start
    - If '@enduml' is missing, returns everything from '@startuml' to end
    - If '@startuml' is missing, returns the original text unchanged
    """

    START_TOKEN = "@startuml"
    END_TOKEN = "@enduml"

    @classmethod
    def extract(cls, text: str) -> str:
        if not text:
            return text

        start_idx = text.lower().find(cls.START_TOKEN)
        if start_idx == -1:
            # No start token → return original (parser will fail naturally if invalid)
            return text.strip()

        # Cut everything before @startuml
        trimmed = text[start_idx:]

        end_idx = trimmed.lower().find(cls.END_TOKEN)
        if end_idx == -1:
            # No @enduml → return until end
            return trimmed.strip()

        # Include the full "@enduml"
        end_idx += len(cls.END_TOKEN)
        return trimmed[:end_idx].strip()