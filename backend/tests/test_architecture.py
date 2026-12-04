"""Architecture test: the domain core imports no adapter, framework or database."""
import ast
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = ("fastapi", "sqlite3", "openai", "anthropic", "httpx", "app.adapters", "app.api", "app.service")


@pytest.mark.parametrize("path", sorted((ROOT / "app" / "core").glob("*.py")), ids=lambda p: p.name)
def test_core_module_is_pure(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module]
    bad = [m for m in names if m.startswith(FORBIDDEN)]
    assert not bad, f"{path.name} imports {bad}"


@pytest.mark.skipif(not shutil.which("lint-imports"), reason="import-linter not installed")
def test_import_linter_contracts():
    p = subprocess.run(["lint-imports"], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0 and "0 broken" in p.stdout, p.stdout + p.stderr
