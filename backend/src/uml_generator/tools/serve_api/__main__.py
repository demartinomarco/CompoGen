"""Module to serve the UML Generator API.

This module provides a command-line interface to start the FastAPI application
using uvicorn.
"""
from __future__ import annotations

import argparse

import uvicorn
from uml_generator.env import load_project_env


def main() -> None:
    """Start the UML Generator API server.

    Parses command-line arguments for host, port, and reload settings,
    loads environment variables from a .env file, and starts the
    uvicorn server.
    """
    parser = argparse.ArgumentParser(description="Run the UML Generator API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    load_project_env()
    uvicorn.run(
        "uml_generator.api.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
