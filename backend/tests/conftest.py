"""Shared test setup: an isolated database and Git repo, rules reasoning (no LLM calls,
deterministic), no OTLP export and no telemetry backends, so the suite runs anywhere."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_TMP = Path(tempfile.mkdtemp(prefix="cha-tests-"))
os.environ.update({
    "CHA_DB": str(_TMP / "test.db"),
    "CHA_MESH_REPO": str(_TMP / "mesh-repo"),
    "CHA_REASONING": "rules",
    "CHA_OTLP_EXPORT": "0",
    "CHA_WORKER": "inline",
    "CHA_PROM_URL": "http://127.0.0.1:9",
    "CHA_LOKI_URL": "http://127.0.0.1:9",
    "CHA_TEMPO_URL": "http://127.0.0.1:9",
})
for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CHA_REMEDIATION"):
    os.environ.pop(k, None)
sys.path.insert(0, str(ROOT))

FIXTURES = ROOT / "tests_ref" / "acceptance"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.api.main import app
    return TestClient(app)


def _token(client, user: str, pw: str) -> dict[str, str]:
    r = client.post("/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture(scope="session")
def admin(client):
    return _token(client, "admin", "admin123")


@pytest.fixture(scope="session")
def sre(client):
    return _token(client, "sre", "sre123")


@pytest.fixture(scope="session")
def viewer(client):
    return _token(client, "viewer", "viewer123")


@pytest.fixture()
def fresh(client, admin):
    """Reset demo data (and the live SLO override) before a test."""
    client.delete("/slo/objective", headers=admin)
    assert client.post("/reset", headers=admin).status_code == 200
    return client
