"""Each end-to-end verification script (R1-R17, 14C, ML, logs) must pass as-is."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = sorted(p.name for p in (ROOT / "scripts").glob("verify_*.py"))


@pytest.mark.slow
@pytest.mark.parametrize("script", SCRIPTS)
def test_verify_script(script, tmp_path):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "CHA_DB": str(tmp_path / "v.db"), "CHA_MESH_REPO": str(tmp_path / "mesh")}
    p = subprocess.run([sys.executable, "-I", f"scripts/{script}"], cwd=ROOT, env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=900)
    tail = "\n".join(p.stdout.strip().splitlines()[-15:])
    assert p.returncode == 0, f"{script} failed:\n{tail}\n{p.stderr[-1500:]}"
