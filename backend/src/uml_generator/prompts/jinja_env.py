from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined


@lru_cache(maxsize=None)
def get_jinja_environment(templates_dir: str | Path) -> Environment:
    return Environment(
        loader=FileSystemLoader(str(Path(templates_dir))),
        undefined=StrictUndefined,
        autoescape=False,
    )
