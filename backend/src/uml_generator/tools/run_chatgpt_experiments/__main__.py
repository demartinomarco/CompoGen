"""
Module to run ChatGPT experiments for UML generation.

This script loads environment variables and initiates remote experiments
using the OpenAI model host.
"""
from uml_generator.domains.models import ModelHost
from dotenv import load_dotenv
from uml_generator.presets.generation.remote_runner import run_remote_experiments

load_dotenv()
run_remote_experiments([ModelHost.OPENAI])
