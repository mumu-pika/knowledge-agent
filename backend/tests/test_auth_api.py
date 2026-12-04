import os

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.service import hash_password
from app.db.models import Base, Conversation, User
from app.db.session import get_db
from app.main import app

os.environ["KNOWLEDGE_AGENT_SESSION_SECRET"] = "test-only-secret-with-enough-entropy-for-hs256"
os.environ["KA_COOKIE_SECURE"] = "false"


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add_all([
        User(id="alice", tenant_id="acme", username="alice", password_hash=hash_password("secret")),
        User(id="bob", tenant_id="acme", username="bob", password_hash=hash_password("secret")),
        Conversation(id="bob-chat", user_id="bob", tenant_id="acme", title="Private"),
    ])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app), db


def test_desktop_login_cannot_read_another_users_conversation() -> None:
    client, db = make_client()
    try:
        login = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop"
        })
        assert login.status_code == 200
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/conversations/bob-chat", headers=headers).status_code == 404
        created = client.post("/api/conversations", json={"title": "Mine", "user_id": "bob"}, headers=headers)
        assert created.status_code == 201
        assert db.get(Conversation, created.json()["id"]).user_id == "alice"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_web_cookie_requires_csrf_header_for_mutation() -> None:
    client, db = make_client()
    try:
        unauthenticated = client.get("/api/auth/session")
        assert unauthenticated.status_code == 401
        assert unauthenticated.headers["Cache-Control"] == "private, no-store"
        login = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "web"
        })
        assert login.status_code == 200
        assert login.headers["Cache-Control"] == "private, no-store"
        assert "access_token" not in login.json()
        session = client.get("/api/auth/session")
        assert session.json()["user_id"] == "alice"
        assert session.headers["Cache-Control"] == "private, no-store"
        assert client.post("/api/conversations", json={"title": "Mine"}).status_code == 403
        csrf = login.json()["csrf_token"]
        assert client.post("/api/conversations", json={"title": "Mine"}, headers={"X-CSRF-Token": csrf}).status_code == 201
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_repeated_failed_login_is_rate_limited() -> None:
    client, db = make_client()
    try:
        for _ in range(5):
            assert client.post("/api/auth/login", json={
                "tenant_id": "acme", "username": "unknown-rate-limit", "password": "bad",
                "client": "desktop"}).status_code == 401
        blocked = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "unknown-rate-limit", "password": "bad",
            "client": "desktop"})
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_password_change_invalidates_existing_desktop_token() -> None:
    client, db = make_client()
    try:
        login = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop"
        })
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/auth/session", headers=headers).status_code == 200

        user = db.get(User, "alice")
        user.password_hash = hash_password("new-secret")
        db.commit()

        assert client.get("/api/auth/session", headers=headers).status_code == 401
        assert client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop"
        }).status_code == 401
        assert client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "new-secret", "client": "desktop"
        }).status_code == 200
    finally:
        app.dependency_overrides.clear()
        db.close()
