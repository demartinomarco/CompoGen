"""Loading of the project `.env` file.

The secrets (`LLAMA_CPP_BASE_URL`, `LLAMA_CPP_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`,
`MISTRAL_API_KEY`, ...) live in a `.env` file at the repository root, next to `backend/`.
The CLI tools and the services call `load_project_env()` instead of a bare `load_dotenv()`,
which only finds the file by searching upwards from the working directory.

Variables already set in the process environment always win over the file.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

ENV_FILE_VARIABLE = "COMPOGEN_ENV_FILE"

# src/uml_generator/env.py -> parents: uml_generator, src, backend, <repo root>
_REPO_ROOT = Path(__file__).resolve().parents[3]


def find_project_env() -> Path | None:
    """Locates the `.env` file to load.

    The lookup order is:
    1. the file named by the `COMPOGEN_ENV_FILE` environment variable;
    2. `.env` at the repository root (for a source checkout or an editable install);
    3. the first `.env` found searching upwards from the working directory.

    Returns:
        The path of the `.env` file, or None if there is none.
    """
    explicit = os.environ.get(ENV_FILE_VARIABLE)
    if explicit:
        path = Path(explicit).expanduser()
        return path if path.is_file() else None

    repo_env = _REPO_ROOT / ".env"
    if repo_env.is_file():
        return repo_env

    found = find_dotenv(usecwd=True)
    return Path(found) if found else None


def load_project_env() -> Path | None:
    """Loads the project `.env` file into `os.environ` without overriding set variables.

    Returns:
        The path of the loaded file, or None if no `.env` file was found.
    """
    path = find_project_env()
    if path is None:
        return None

    load_dotenv(path, override=False)
    return path
