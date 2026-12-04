"""Lightweight authentication + role-based authorisation.

Seeded demo accounts with roles are sufficient for this challenge (statement
Section 3: "Role switching or seeded demo accounts are sufficient. Production
identity management is outside the required scope."). Tokens are HMAC-signed
(stdlib only); no external auth service.

Roles map to the statement's users:
  admin   - platform engineer (mesh/GitOps owner): everything
  sre     - SRE on call: approve, execute, verify, close, seed
  viewer  - service owner / engineering manager: read only
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from typing import Any, Optional

SECRET = os.environ.get("CHA_SECRET", "dev-secret-change-me").encode()
TOKEN_TTL = 8 * 3600  # seconds

# role -> permissions
PERMISSIONS = {
    "admin":  {"read", "approve", "execute", "verify", "close", "seed", "reset", "reject", "configure"},
    "sre":    {"read", "approve", "execute", "verify", "close", "seed", "reject"},
    "viewer": {"read"},
}

CONFIG_USERS = Path(__file__).resolve().parents[1] / "config" / "users.yaml"

# Built-in demo accounts (used if config/users.yaml is absent). DEMO ONLY.
DEMO_USERS = {
    "admin":  {"password": "admin123",  "role": "admin",  "name": "Platform Engineer"},
    "sre":    {"password": "sre123",    "role": "sre",     "name": "SRE On-Call"},
    "viewer": {"password": "viewer123", "role": "viewer",  "name": "Service Owner / Manager"},
}


def _users() -> dict[str, dict[str, Any]]:
    try:
        import yaml
        if CONFIG_USERS.exists():
            data = yaml.safe_load(CONFIG_USERS.read_text(encoding="utf-8")) or {}
            return data.get("users", DEMO_USERS)
    except Exception:
        pass
    return DEMO_USERS


def authenticate(username: str, password: str) -> Optional[dict[str, Any]]:
    u = _users().get(username)
    if not u:
        return None
    ok = hmac.compare_digest(str(u.get("password", "")), password)
    if not ok:
        return None
    return {"username": username, "role": u.get("role", "viewer"), "name": u.get("name", username)}


# ---- token ----
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue_token(user: dict[str, Any]) -> str:
    payload = {"sub": user["username"], "role": user["role"], "name": user.get("name"),
               "exp": int(time.time()) + TOKEN_TTL}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_token(token: str) -> Optional[dict[str, Any]]:
    try:
        body, sig = token.split(".", 1)
        expected = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_unb64(body))
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def can(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, set())
