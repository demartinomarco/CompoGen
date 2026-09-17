"""Module for running Gemini experiments.

This module loads environment variables and executes remote experiments specifically
for the Gemini model host.
"""
from uml_generator.domains.models import ModelHost
from dotenv import load_dotenv
from uml_generator.presets.generation.remote_runner import run_remote_experiments

load_dotenv()
run_remote_experiments([ModelHost.GEMINI])
