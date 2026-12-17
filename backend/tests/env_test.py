"""Tests of the project .env loading (uml_generator.env)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from uml_generator import env


def test_explicit_env_file_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / "custom.env"
    env_file.write_text("COMPOGEN_TEST_VARIABLE=from-file\n", encoding="utf-8")
    monkeypatch.setenv(env.ENV_FILE_VARIABLE, str(env_file))
    monkeypatch.delenv("COMPOGEN_TEST_VARIABLE", raising=False)

    assert env.load_project_env() == env_file
    assert os.environ["COMPOGEN_TEST_VARIABLE"] == "from-file"


def test_process_environment_is_not_overridden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / "custom.env"
    env_file.write_text("COMPOGEN_TEST_VARIABLE=from-file\n", encoding="utf-8")
    monkeypatch.setenv(env.ENV_FILE_VARIABLE, str(env_file))
    monkeypatch.setenv("COMPOGEN_TEST_VARIABLE", "from-process")

    env.load_project_env()

    assert os.environ["COMPOGEN_TEST_VARIABLE"] == "from-process"


def test_missing_explicit_file_loads_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(env.ENV_FILE_VARIABLE, str(tmp_path / "missing.env"))

    assert env.load_project_env() is None


def test_repo_root_env_is_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.delenv(env.ENV_FILE_VARIABLE, raising=False)
    monkeypatch.setattr(env, "_REPO_ROOT", tmp_path)

    assert env.find_project_env() == tmp_path / ".env"


def test_repo_root_is_the_parent_of_backend() -> None:
    assert (env._REPO_ROOT / "backend" / "src" / "uml_generator" / "env.py").is_file()
