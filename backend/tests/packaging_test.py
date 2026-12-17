"""Static checks of the packaging (pyproject.toml, requirements/*.txt) and of the CLI entry points."""
from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = tomllib.loads((BACKEND_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
TOOLS_DIR = BACKEND_ROOT / "src" / "uml_generator" / "tools"

# The ICSA dependency set of `dev-icsa` (backend/src/requirements.txt), with its pins.
ICSA_PINS = {
    "setuptools": ">=61.0.0",
    "requests": "~=2.32.5",
    "dynaconf": "~=3.2.13",
    "jinja2": "~=3.1.6",
    "pydantic": "~=2.12.5",
    "numpy": "~=2.2.6",
    "python-dotenv": "~=1.2.2",
    "torch": "~=2.9.1",
    "transformers": "~=4.56.2",
    "accelerate": "~=1.13.0",
    "bitsandbytes": "~=0.49.2",
    "llama-cpp-python": "==0.3.20",
    "sentence-transformers": "~=5.4.1",
    "openai": "~=2.33.0",
    "mistralai": "~=1.11.1",
    "google-genai": "~=1.73.1",
    "tree-sitter": "==0.22.3",
    "tree-sitter-python": "==0.21.0",
    "codebleu": "==0.7.0",
    "isographs": " @ git+https://github.com/vincenzo-scotti/graphs_alignment.git@3704c4c32c08214d41cf076a632976318f6521ed",
    "nltk": "~=3.9.4",
    "textstat": "~=0.7.13",
    "networkx": "~=3.4.2",
}
REPLICATION_ONLY = {"llama-cpp-python", "sentence-transformers", "transformers", "accelerate", "bitsandbytes"}
SERVICE_GROUPS = ("core", "generation", "evaluation", "search", "api", "mcp")


def read_requirements(path: Path) -> dict[str, str]:
    """Parses a requirements file into {name: specifier}."""
    requirements: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.match(r"^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(.*)$", line)
        assert match, line
        requirements[match.group(1).lower()] = match.group(3)
    return requirements


def group(name: str) -> dict[str, str]:
    return read_requirements(BACKEND_ROOT / "requirements" / f"{name}.txt")


def default_dependencies() -> dict[str, str]:
    files = PYPROJECT["tool"]["setuptools"]["dynamic"]["dependencies"]["file"]
    merged: dict[str, str] = {}
    for file in files:
        merged.update(read_requirements(BACKEND_ROOT / file))
    return merged


def test_default_install_keeps_every_icsa_pin() -> None:
    dependencies = default_dependencies()

    for name, specifier in ICSA_PINS.items():
        assert dependencies.get(name) == specifier.strip(), name


def test_scipy_is_pinned_for_the_heuristics() -> None:
    assert "scipy" in group("evaluation")


@pytest.mark.parametrize("name", SERVICE_GROUPS)
def test_service_groups_have_no_replication_dependencies(name: str) -> None:
    assert not REPLICATION_ONLY & set(group(name))


def test_replication_group_holds_the_in_process_dependencies() -> None:
    assert REPLICATION_ONLY <= set(group("replication"))
    assert group("replication")["llama-cpp-python"] == "==0.3.20"


def test_every_extra_points_to_a_requirements_file() -> None:
    extras = PYPROJECT["tool"]["setuptools"]["dynamic"]["optional-dependencies"]

    assert set(extras) == {"generation", "evaluation", "search", "api", "mcp", "replication", "dev", "analysis"}
    for spec in extras.values():
        for file in spec["file"]:
            assert (BACKEND_ROOT / file).is_file(), file


def test_namespace_packages_are_discovered() -> None:
    find = PYPROJECT["tool"]["setuptools"]["packages"]["find"]

    assert find["where"] == ["src"] and find["namespaces"] is True


@pytest.mark.parametrize("script", sorted(PYPROJECT["project"]["scripts"]))
def test_console_script_resolves_to_a_main_function(script: str) -> None:
    target = PYPROJECT["project"]["scripts"][script]
    module, function = target.split(":")
    path = BACKEND_ROOT / "src" / Path(*module.split(".")).with_suffix(".py")

    tree = ast.parse(path.read_text(encoding="utf-8"))

    assert function in {
        node.name for node in tree.body if isinstance(node, ast.FunctionDef)
    }, f"{script}: {target}"


@pytest.mark.parametrize("main_file", sorted(TOOLS_DIR.glob("*/__main__.py")), ids=lambda p: p.parent.name)
def test_tool_has_main_and_does_no_work_at_import(main_file: Path) -> None:
    tree = ast.parse(main_file.read_text(encoding="utf-8"))

    assert any(isinstance(node, ast.FunctionDef) and node.name == "main" for node in tree.body)
    for node in tree.body:
        if isinstance(node, ast.Expr) and not isinstance(node.value, ast.Constant):
            pytest.fail(f"{main_file.parent.name}: module-level call at line {node.lineno}")


@pytest.mark.parametrize("main_file", sorted(TOOLS_DIR.glob("*/__main__.py")), ids=lambda p: p.parent.name)
def test_tool_loads_the_project_env(main_file: Path) -> None:
    source = main_file.read_text(encoding="utf-8")

    assert "load_dotenv" not in source
