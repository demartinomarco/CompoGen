"""
Run remote experiments for UML generation.

This module serves as the entry point for running remote experiments across
a predefined set of model hosts (Mistral, Gemini, and OpenAI). It loads
environment variables and executes the remote runner.
"""
from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.generation.remote_runner import run_remote_experiments

load_dotenv()
run_remote_experiments([ModelHost.MISTRAL, ModelHost.GEMINI, ModelHost.OPENAI])
