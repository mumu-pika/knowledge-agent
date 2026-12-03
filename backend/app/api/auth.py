import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.rate_limit import clear_failures, record_failure, retry_after
from app.auth.service import COOKIE_NAME, Principal, authenticate, issue_token, resolve_principal
from app.db.session import get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    tenant_id: str
    username: str
    password: str
    client: Literal["web", "desktop"]


@router.post("/login")
def login(payload: LoginRequest, response: Response, request: Request,
          db: Session = Depends(get_db)) -> dict:
    key = (payload.tenant_id, payload.username, request.client.host if request.client else "unknown")
    wait = retry_after(key)
    if wait:
        raise HTTPException(429, "too many login attempts", headers={"Retry-After": str(wait)})
    user = authenticate(db, payload.tenant_id, payload.username, payload.password)
    if not user:
        record_failure(key)
        raise HTTPException(401, "invalid credentials")
    clear_failures(key)
    token, csrf = issue_token(user, payload.client)
    if payload.client == "web":
        response.set_cookie(
            COOKIE_NAME, token, httponly=True, secure=os.getenv("KA_COOKIE_SECURE", "true") == "true",
            samesite="strict", max_age=1800,
        )
        return {"user_id": user.id, "csrf_token": csrf}
    return {"user_id": user.id, "access_token": token}


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/session")
def session(principal: Principal = Depends(resolve_principal)) -> dict:
    return {"user_id": principal.user_id, "tenant_id": principal.tenant_id,
            "csrf_token": principal.csrf_token}
