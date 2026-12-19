"""Architecture rules the code base follows, checked statically so violations fail CI.

The sources scanned here are parsed, never imported, so the checks need no database or network.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "websocket", "api_route"}


def _modules(*subdirs: str) -> Iterator[tuple[Path, ast.Module]]:
    for subdir in subdirs:
        for path in sorted((ROOT / subdir).rglob("*.py")):
            yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _is_route_decorator(decorator: ast.expr) -> bool:
    """True for ``@router.get(...)`` / ``@app.websocket(...)`` style FastAPI registrations."""
    return (
        isinstance(decorator, ast.Call)
        and isinstance(decorator.func, ast.Attribute)
        and decorator.func.attr in ROUTE_METHODS
        and isinstance(decorator.func.value, ast.Name)
        and decorator.func.value.id in {"router", "app"}
    )


def test_route_handlers_are_async() -> None:
    """The API is async end to end: a plain ``def`` route would run in the thread pool, away from the async pool."""
    offenders = [
        f"{path.relative_to(ROOT)}:{node.lineno} {node.name}"
        for path, tree in _modules("api")
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and any(_is_route_decorator(d) for d in node.decorator_list)
    ]
    assert not offenders, f"route handlers must be `async def`: {offenders}"


def test_route_scan_is_not_vacuous() -> None:
    """If the decorator style changes and the scan above stops matching, fail loudly instead of passing."""
    found = sum(
        isinstance(node, ast.AsyncFunctionDef) and any(_is_route_decorator(d) for d in node.decorator_list)
        for _path, tree in _modules("api")
        for node in ast.walk(tree)
    )
    assert found >= 10, f"only {found} async route handlers found; update _is_route_decorator"


def _mark_names(node: ast.AST) -> set[str]:
    """Names ``X`` of every ``pytest.mark.X`` reference inside *node* (a decorator or a pytestmark value)."""
    return {
        child.attr
        for child in ast.walk(node)
        if isinstance(child, ast.Attribute)
        and isinstance(child.value, ast.Attribute)
        and child.value.attr == "mark"
        and isinstance(child.value.value, ast.Name)
        and child.value.value.id == "pytest"
    }


def _module_marks(tree: ast.Module) -> set[str]:
    marks: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets):
            marks |= _mark_names(node.value)
    return marks


def test_integration_tests_are_marked_integration() -> None:
    """Everything under tests/integration needs the Oracle container, so it must be deselectable by marker."""
    unmarked: list[str] = []
    checked = 0
    for path in sorted((ROOT / "tests" / "integration").glob("test_*.py")):
        checked += 1
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if "integration" in _module_marks(tree):
            continue
        for node in tree.body:
            is_test = isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef) and node.name.startswith("test_")
            is_test_class = isinstance(node, ast.ClassDef) and node.name.startswith("Test")
            if (is_test or is_test_class) and not any("integration" in _mark_names(d) for d in node.decorator_list):
                unmarked.append(f"{path.relative_to(ROOT)}::{node.name}")
    assert checked, "no integration test modules found"
    assert not unmarked, f"missing @pytest.mark.integration: {unmarked}"


def test_pydantic_v2_api_only() -> None:
    """Models use the pydantic v2 API: no ``pydantic.v1`` shim, ``@validator`` or ``class Config``."""
    offenders: list[str] = []
    for path, tree in _modules("api", "collectors", "scripts"):
        rel = path.relative_to(ROOT)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("pydantic.v1"):
                offenders.append(f"{rel}:{node.lineno} imports pydantic.v1")
            elif isinstance(node, ast.ImportFrom) and node.module == "pydantic":
                offenders.extend(
                    f"{rel}:{node.lineno} imports {alias.name}"
                    for alias in node.names
                    if alias.name in {"validator", "root_validator"}
                )
            elif isinstance(node, ast.ClassDef):
                offenders.extend(
                    f"{rel}:{inner.lineno} nested class Config in {node.name}"
                    for inner in node.body
                    if isinstance(inner, ast.ClassDef) and inner.name == "Config"
                )
    assert not offenders, offenders


@pytest.mark.parametrize("subdir", ["api", "collectors", "scripts"])
def test_oracledb_is_async_thin_only(subdir: str) -> None:
    """oracledb runs in async thin mode: no blocking connect/pool and no thick-mode client.

    ruff's TID251 (pyproject.toml banned-api) flags the same calls on the lint gate; this test also covers
    ``from oracledb import connect`` style imports.
    """
    banned = {"connect", "create_pool", "init_oracle_client"}
    offenders: list[str] = []
    for path, tree in _modules(subdir):
        rel = path.relative_to(ROOT)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and node.attr in banned
                and isinstance(node.value, ast.Name)
                and node.value.id == "oracledb"
            ):
                offenders.append(f"{rel}:{node.lineno} oracledb.{node.attr}")
            elif isinstance(node, ast.ImportFrom) and node.module == "oracledb":
                offenders.extend(
                    f"{rel}:{node.lineno} from oracledb import {alias.name}"
                    for alias in node.names
                    if alias.name in banned
                )
    assert not offenders, offenders
