"""Gateway core (PLAN M5): database models, migrations, auth, rate limiting and service clients.

The FastAPI app that uses it is ``uml_generator.services.api.app``. Nothing here imports model
runtimes (torch, llama_cpp, sentence_transformers): the gateway only talks HTTP to the compute services.
"""
