"""Shared API dependencies: the one IncidentService, authentication and error mapping.
Route modules (app/api/routes/*) and app/api/main.py import from here, so no module
imports main and the routers stay independent."""
from __future__ import annotations

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer

from app.auth import can, verify_token
from app.service import IncidentService, NotFound

svc = IncidentService()
from app import analysis as _an_slo
_an_slo.set_slo_provider(lambda: svc.slo)   # R1: Part II reads the live objective too

SCENARIOS = list("ABCDEFGH")
ADVANCED = list("IJKLMNOP") + ["Q"]


def _adv(fn, scenario: str):
    """Run a Part II analysis for an advanced scenario I-Q (404 otherwise)."""
    if scenario not in ADVANCED:
        raise NotFound("advanced-scenario", scenario)
    try:
        return fn(scenario)
    except FileNotFoundError:
        raise NotFound("advanced-scenario", scenario)


# ---- auth dependencies ----
# Both schemes read the same "Authorization: Bearer <token>" header; two are declared so the
# Swagger "Authorize" dialog offers username/password login as well as pasting a token.
_oauth2 = OAuth2PasswordBearer(tokenUrl="auth/token", scheme_name="OAuth2Password", auto_error=False,
                               description="Demo login: admin / admin123, sre / sre123, viewer / viewer123")
_bearer = HTTPBearer(scheme_name="BearerToken", auto_error=False,
                     description="Paste the `token` returned by POST /auth/login")


def current_user(token: str | None = Depends(_oauth2),
                 creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    token = token or (creds.credentials if creds else None)
    if not token:
        raise HTTPException(status_code=401, detail="authentication required")
    payload = verify_token(token.strip())
    if not payload:
        raise HTTPException(status_code=401, detail="invalid or expired token")
    return payload


def require(permission: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if not can(user.get("role", ""), permission):
            raise HTTPException(status_code=403,
                                detail=f"role '{user.get('role')}' lacks permission '{permission}'")
        return user
    return dep


# ---- error mapping (Section 12) ----
def _error(code: str, status: int, message: str, detail: str = "") -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "message": message, "detail": detail})


