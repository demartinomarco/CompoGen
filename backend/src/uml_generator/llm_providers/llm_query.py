from abc import ABC, abstractmethod
from typing import List

from uml_generator.core.data_loader import Experiment
from uml_generator.utils.chat_message import Message
from uml_generator.utils.config import settings


class LLMQuery(ABC):
    """Abstract base class for LLM query implementations."""

    def __init__(self):
        """Initialize with configuration from dynaconf."""
        self.config = settings.get(f"LLM.{self.__class__.__name__.upper()}", {})

    @abstractmethod
    def send(
        self,
        prompt: List[Message],
        experiment: Experiment | None = None,
        log: bool = False,
    ) -> str:
        """Send a prompt to the LLM and return the response.

        Args:
            prompt: List of Message objects representing the conversation
            experiment: The experiment context for the template
            log: Whether to log the response as it streams

        Returns:
            The complete response from the LLM as a string
        """
        pass
