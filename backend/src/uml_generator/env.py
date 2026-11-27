"""Loading of the project `.env` file.

The secrets (`LLAMA_CPP_BASE_URL`, `LLAMA_CPP_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`,
`MISTRAL_API_KEY`, ...) live in a `.env` file at the repository root, next to `backend/`.
The CLI tools and the services call `load_project_env()` instead of a bare `load_dotenv()`,
which only finds the file by searching upwards from the working directory.

Variables already set in the process environment always win over the file.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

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


# --- llama.cpp endpoint (llama-swap / llama-server) ------------------------------------------------

LLAMA_CPP_BASE_URL_VARIABLE = "LLAMA_CPP_BASE_URL"
LLAMA_CPP_API_KEY_VARIABLE = "LLAMA_CPP_API_KEY"


def normalize_openai_base_url(base_url: str) -> str:
    """Returns the OpenAI-compatible API root (ending in `/v1`) of a llama.cpp endpoint.

    `LLAMA_CPP_BASE_URL` may be given either as the server root (`http://host:8080`) or as
    the API root (`http://host:8080/v1`); both point to the same endpoint.

    Args:
        base_url: The configured endpoint URL.

    Returns:
        The URL without a trailing slash, ending in `/v1`.

    Raises:
        ValueError: If the URL is empty.
    """
    url = (base_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("The llama.cpp endpoint URL must not be empty.")
    if not url.endswith("/v1"):
        url += "/v1"
    return url


def endpoint_identity(base_url: str) -> str:
    """Returns a stable, secret-free identity of an OpenAI-compatible endpoint.

    The identity is the lower-cased host (with port, if any) plus the normalized API path
    (ending in `/v1`). Scheme, credentials embedded in the URL, query and fragment are dropped,
    so the identity can be used as a cache key without leaking tokens.

    Args:
        base_url: The configured endpoint URL (server root or `/v1` API root).

    Returns:
        For example `llm:8080/v1`.
    """
    from urllib.parse import urlsplit

    parts = urlsplit((base_url or "").strip())
    host = (parts.hostname or "").lower()
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    path = parts.path.rstrip("/")
    if not path.endswith("/v1"):
        path += "/v1"
    return f"{host}{path}"


_URL_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s'\"<>()\[\]]+")
_HOST_KWARG_RE = re.compile(r"host=(['\"])[^'\"]*\1")
_PORT_KWARG_RE = re.compile(r"\bport=\d+")
_SECRET_VARIABLE_RE = re.compile(r"(_URL|_KEY|_TOKEN|_SECRET|_PASSWORD)$")


def redact(message: str) -> str:
    """Removes URLs, ``host='…'`` fragments and the values of secret-looking env variables from an error
    message: client exceptions (``requests``, ``openai``) quote endpoint URLs, and error events and
    responses reach browsers."""
    for name, value in os.environ.items():
        if not value or not _SECRET_VARIABLE_RE.search(name):
            continue
        secrets = [value]
        if name.endswith("_URL"):
            secrets.append(urlsplit(value if "://" in value else f"//{value}").hostname or "")
        for secret in secrets:
            if len(secret) >= 4 and secret in message:
                message = message.replace(secret, "<redacted>")
    message = _URL_RE.sub("<url>", message)
    message = _PORT_KWARG_RE.sub("port=<redacted>", message)
    return _HOST_KWARG_RE.sub("host=<redacted>", message)
