"""Provides utility functions for configuring and retrieving the Jinja2 environment used for UML prompt generation.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined


@lru_cache(maxsize=None)
def get_jinja_environment(templates_dir: str | Path) -> Environment:
    """Returns a cached Jinja2 environment configured for UML templates.

    Args:
        templates_dir (str | Path): The directory where template files are located.

    Returns:
        Environment: A configured Jinja2 environment with strict undefined variable
            handling and disabled auto-escaping.
    """
    return Environment(
        loader=FileSystemLoader(str(Path(templates_dir))),
        undefined=StrictUndefined,
        autoescape=False,
    )
