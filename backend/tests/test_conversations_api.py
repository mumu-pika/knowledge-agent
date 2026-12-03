import os

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.service import hash_password
from app.db.models import Base, Conversation, Feedback, Message, Run, RunStep, User
from app.db.session import get_db
from app.main import app

os.environ["KNOWLEDGE_AGENT_SESSION_SECRET"] = "test-only-secret-with-enough-entropy-for-hs256"
os.environ["KA_COOKIE_SECURE"] = "false"


def test_owner_can_rename_and_delete_conversation_with_history() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add_all([
        User(id="alice", tenant_id="acme", username="alice", password_hash=hash_password("secret")),
        Conversation(id="chat", user_id="alice", tenant_id="acme", title="旧标题"),
        Message(id="message", conversation_id="chat", role="user", content="问题", citations=[]),
        Run(id="run", conversation_id="chat", user_id="alice", policy_version="v1", status="answered"),
        RunStep(run_id="run", stage="plan", detail={}),
        Feedback(id="feedback", run_id="run", user_id="alice", useful=True),
    ])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        login = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop",
        })
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        renamed = client.patch("/api/conversations/chat", headers=headers, json={"title": "  新标题  "})
        assert renamed.status_code == 200
        assert renamed.json() == {"id": "chat", "title": "新标题"}
        assert client.get("/api/conversations/chat", headers=headers).json()["title"] == "新标题"
        assert client.patch("/api/conversations/chat", headers=headers, json={"title": "  "}).status_code == 422

        deleted = client.delete("/api/conversations/chat", headers=headers)
        assert deleted.status_code == 204
        assert client.get("/api/conversations/chat", headers=headers).status_code == 404
        assert db.get(Conversation, "chat") is None
        assert db.get(Message, "message") is None
        assert db.get(Run, "run") is None
        assert db.get(Feedback, "feedback") is None
        assert db.query(RunStep).count() == 0
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_other_user_cannot_rename_or_delete_conversation() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add_all([
        User(id="alice", tenant_id="acme", username="alice", password_hash=hash_password("secret")),
        User(id="bob", tenant_id="acme", username="bob", password_hash=hash_password("secret")),
        Conversation(id="bob-chat", user_id="bob", tenant_id="acme", title="Bob"),
    ])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        login = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop",
        })
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert client.patch("/api/conversations/bob-chat", headers=headers, json={"title": "Mine"}).status_code == 404
        assert client.delete("/api/conversations/bob-chat", headers=headers).status_code == 404
        assert db.get(Conversation, "bob-chat").title == "Bob"
    finally:
        app.dependency_overrides.clear()
        db.close()
