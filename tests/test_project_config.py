"""The check settings in pyproject.toml stay as AGENTS.md requires."""

import tomllib
from pathlib import Path
from typing import Any

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def load_pyproject() -> dict[str, Any]:
    with PYPROJECT.open("rb") as file:
        return tomllib.load(file)


def test_complexity_limit_is_not_raised() -> None:
    config = load_pyproject()
    assert "C90" in config["tool"]["ruff"]["lint"]["extend-select"]
    assert config["tool"]["ruff"]["lint"]["mccabe"]["max-complexity"] == 10


def test_pytest_collects_only_the_project_tests() -> None:
    config = load_pyproject()
    assert config["tool"]["pytest"]["ini_options"]["testpaths"] == ["tests"]


def test_mypy_checks_the_app_loader_and_evals_packages() -> None:
    config = load_pyproject()
    assert config["tool"]["mypy"]["files"] == ["app", "loader", "evals"]
