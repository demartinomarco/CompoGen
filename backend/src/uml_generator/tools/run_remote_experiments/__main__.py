from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.generation.remote_runner import run_remote_experiments

load_dotenv()
run_remote_experiments([ModelHost.MISTRAL, ModelHost.GEMINI, ModelHost.OPENAI])
