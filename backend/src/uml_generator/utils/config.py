import argparse
import ast
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Tuple

from dynaconf import Dynaconf, loaders
from dynaconf.utils.boxing import DynaBox


def save_config(file_path: Path):
    data = settings.to_dict()
    loaders.write(str(file_path), DynaBox(data).to_dict())

# -----------------------------
# Parsing helpers
# -----------------------------

_TRUE = {"1", "true", "t", "yes", "y", "on"}
_FALSE = {"0", "false", "f", "no", "n", "off"}


def parse_bool(s: str) -> bool:
    v = s.strip().lower()
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    raise argparse.ArgumentTypeError(f"invalid boolean value: {s!r}")


def parse_literal(s: str) -> Any:
    """
    Safely parse Python literals:
      --x='[1,2,3]'
      --x='["a","b"]'
      --x='{"k": 1}'
    """
    try:
        return ast.literal_eval(s)
    except Exception as e:
        raise argparse.ArgumentTypeError(f"invalid literal: {s!r} ({e})") from e


def infer_type(default: Any):
    if isinstance(default, bool):
        return parse_bool, "{true|false}"
    if isinstance(default, int) and not isinstance(default, bool):
        return int, "INT"
    if isinstance(default, float):
        return float, "FLOAT"
    if isinstance(default, (list, dict)):
        return parse_literal, "LITERAL"
    return str, "STR"


# -----------------------------
# Normalization helpers
# -----------------------------


def lower_keys(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k).lower(): lower_keys(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [lower_keys(v) for v in obj]
    return obj


def iter_paths(obj: Any, prefix: str = "") -> Iterable[Tuple[str, Any]]:
    """
    Expose only:
      - scalar leaves
      - lists as a whole
    Dicts are namespaces only (not CLI flags).
    """
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else k
            yield from iter_paths(v, path)
        return

    if isinstance(obj, list):
        yield prefix, obj
        return

    yield prefix, obj


# -----------------------------
# Applying overrides
# -----------------------------


def set_by_path(settings: Dynaconf, path: str, value: Any) -> None:
    settings.set(path, value)


# -----------------------------
# Config setup
# -----------------------------

DEFAULT_CONFIG = "./resources/configs/settings.toml"


def parse_bootstrap_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """
    First-stage parser: only reads --config so we can load the right settings file
    before generating the full CLI.
    """
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument(
        "--config",
        type=str,
        default=DEFAULT_CONFIG,
        help="path to settings file (replaces default)",
    )
    return p.parse_known_args(argv)[0]


def setup_config(argv: Optional[list[str]] = None) -> Dynaconf:
    """
    Priority:
      CLI overrides (full parser) > env > chosen settings file
    """
    bootstrap = parse_bootstrap_args(argv)
    config_path = Path(bootstrap.config)

    settings = Dynaconf(
        envvar_prefix="LLM",
        load_dotenv=True,
        settings_files=[str(config_path)],
    )

    snapshot: Dict[str, Any] = settings.as_dict()

    # don't expose this as a CLI flag
    snapshot.pop("LOAD_DOTENV", None)

    # lowercase view for CLI + for setting paths
    snapshot = lower_keys(snapshot)

    parser = argparse.ArgumentParser(description="LLM Query Application")

    # include the config flag in the full parser too (so it appears in -h)
    parser.add_argument(
        "--config",
        type=str,
        default=str(config_path),
        help="path to settings file (replaces default)",
    )

    # Build flags from config leaves
    for path, default in iter_paths(snapshot):
        if not path:
            continue
        if path == "load_dotenv":
            continue

        arg_type, metavar = infer_type(default)
        dest = path.replace(".", "__")

        parser.add_argument(
            f"--{path}",
            dest=dest,
            default=None,
            type=arg_type,
            metavar=metavar,
        )

    args, _ = parser.parse_known_args(argv)

    # Apply CLI overrides (ignore --config)
    for dest, value in vars(args).items():
        if dest == "config" or value is None:
            continue
        path = dest.replace("__", ".")
        set_by_path(settings, path, value)

    return settings


settings = setup_config()
