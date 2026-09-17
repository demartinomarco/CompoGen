"""Module to run Mistral experiments.

This script loads environment variables and executes remote experiments
specifically for the Mistral model host.
"""
from uml_generator.domains.models import ModelHost
from dotenv import load_dotenv
from uml_generator.presets.generation.remote_runner import run_remote_experiments

load_dotenv()
run_remote_experiments([ModelHost.MISTRAL])
