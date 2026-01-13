"""
UML Generator - A tool for generating UML diagrams from natural language descriptions.
"""

__version__ = "0.1.0"
__author__ = "Marco Demartino"
__email__ = "marco.demartino@student.kit.edu.com"

from .llm_providers.local_model import LocalModel

# Import key classes for easier access
from .llm_providers.ollama import OLLama

# Define what gets imported with "from uml_generator import *"
__all__ = [
    "OLLama",
    "LocalModel",
]
