"""The model catalog seed step (``uml_generator.tools.seed_model_catalog``): on the first start of a
containerized deployment it copies the packaged overlay to the writable ``$COMPOGEN_MODELS_PATH``
(the compose ``model-catalog`` volume); every later run keeps the existing file, so admin edits
survive restarts and image rebuilds."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from uml_generator.domains.capabilities import MODELS_PATH_ENV
from uml_generator.tools.seed_model_catalog import __main__ as seed_tool


def test_seed_copies_the_packaged_overlay(tmp_path: Path) -> None:
    target = tmp_path / "model-catalog" / "models.json"  # the parent does not exist yet
    packaged = tmp_path / "packaged.json"
    packaged.write_text(json.dumps({"models": []}), encoding="utf-8")
    message = seed_tool.seed(target, packaged)
    assert message is not None and str(target) in message
    assert json.loads(target.read_text(encoding="utf-8")) == {"models": []}
    # No leftover temporary file (the write is atomic via os.replace).
    assert list(target.parent.iterdir()) == [target]


def test_seed_keeps_an_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "models.json"
    target.write_text('{"keep": true}', encoding="utf-8")
    packaged = tmp_path / "packaged.json"
    packaged.write_text('{"models": []}', encoding="utf-8")
    assert seed_tool.seed(target, packaged) is None
    assert target.read_text(encoding="utf-8") == '{"keep": true}'


def test_seed_without_a_packaged_copy_fails(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="packaged model catalog"):
        seed_tool.seed(tmp_path / "models.json", tmp_path / "missing.json")


def test_main_without_the_env_is_a_noop(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(MODELS_PATH_ENV, raising=False)
    seed_tool.main()
    assert "nothing to seed" in capsys.readouterr().out


def test_main_seeds_then_keeps_the_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "model-catalog" / "models.json"
    packaged = tmp_path / "packaged.json"
    packaged.write_text(json.dumps({"version": 2, "models": []}), encoding="utf-8")
    monkeypatch.setenv(MODELS_PATH_ENV, str(target))
    monkeypatch.setattr(seed_tool, "packaged_models_path", lambda: packaged)

    seed_tool.main()
    assert "seeded" in capsys.readouterr().out
    assert json.loads(target.read_text(encoding="utf-8")) == {"version": 2, "models": []}

    # The second run (the next `docker compose up`) keeps the file as it is.
    target.write_text(json.dumps({"version": 2, "models": [{"model": "edited"}]}), encoding="utf-8")
    seed_tool.main()
    out = capsys.readouterr().out
    assert "already exists" in out
    assert json.loads(target.read_text(encoding="utf-8"))["models"] == [{"model": "edited"}]


def test_main_fails_when_neither_copy_exists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(MODELS_PATH_ENV, str(tmp_path / "models.json"))
    monkeypatch.setattr(seed_tool, "packaged_models_path", lambda: tmp_path / "missing.json")
    with pytest.raises(SystemExit) as exit_info:
        seed_tool.main()
    assert exit_info.value.code == 1
    assert "packaged model catalog" in capsys.readouterr().err


def test_the_packaged_copy_is_the_shipped_overlay() -> None:
    # The seed source must be the real catalog file (a broken one would seed every deployment).
    packaged = seed_tool.packaged_models_path()
    assert packaged.is_file(), packaged
    parsed = json.loads(packaged.read_text(encoding="utf-8"))
    assert isinstance(parsed.get("models"), list)