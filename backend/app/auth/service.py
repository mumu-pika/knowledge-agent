import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.session import get_db

_password_hasher = PasswordHasher()
COOKIE_NAME = "ka_session"


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    csrf_token: str | None = None


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def _password_version(user: User) -> str:
    return hashlib.sha256(user.password_hash.encode("utf-8")).hexdigest()


def authenticate(db: Session, tenant_id: str, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.tenant_id == tenant_id, User.username == username))
    if not user or not user.active:
        return None
    try:
        return user if _password_hasher.verify(user.password_hash, password) else None
    except VerifyMismatchError:
        return None


def _secret() -> str:
    secret = os.getenv("KNOWLEDGE_AGENT_SESSION_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("KNOWLEDGE_AGENT_SESSION_SECRET must be at least 32 characters")
    return secret


def issue_token(user: User, client: str) -> tuple[str, str | None]:
    csrf = uuid4().hex if client == "web" else None
    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "tenant": user.tenant_id,
        "client": client,
        "iat": now,
        "exp": now + timedelta(minutes=30),
        "jti": uuid4().hex,
        "pwdv": _password_version(user),
    }
    if csrf:
        payload["csrf"] = csrf
    return jwt.encode(payload, _secret(), algorithm="HS256"), csrf


def resolve_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    authorization = request.headers.get("Authorization", "")
    cookie = request.cookies.get(COOKIE_NAME)
    if authorization and cookie:
        raise HTTPException(401, "ambiguous credentials")
    if authorization:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "invalid credentials")
        token = authorization[7:]
        expected_client = "desktop"
    elif cookie:
        token = cookie
        expected_client = "web"
    else:
        raise HTTPException(401, "authentication required")
    try:
        payload = jwt.decode(token, _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "invalid credentials") from None
    if payload.get("client") != expected_client:
        raise HTTPException(401, "invalid credential transport")
    user = db.get(User, payload.get("sub"))
    if not user or not user.active or user.tenant_id != payload.get("tenant"):
        raise HTTPException(401, "invalid credentials")
    if not hmac.compare_digest(str(payload.get("pwdv", "")), _password_version(user)):
        raise HTTPException(401, "invalid credentials")
    if expected_client == "web" and request.method not in {"GET", "HEAD", "OPTIONS"}:
        if not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), payload.get("csrf", "")):
            raise HTTPException(403, "CSRF token required")
    return Principal(user_id=user.id, tenant_id=user.tenant_id,
                     csrf_token=payload.get("csrf") if expected_client == "web" else None)
