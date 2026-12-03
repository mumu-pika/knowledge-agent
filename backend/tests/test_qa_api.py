import os

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.qa import get_question_harness
from app.auth.service import hash_password
from app.db.models import (
    Base,
    Chunk,
    Conversation,
    Document,
    DocumentGrant,
    DocumentVersion,
    Run,
    User,
)
from app.db.session import get_db
from app.harness.types import AnswerResult
from app.knowledge.retriever import Evidence
from app.main import app
from app.qa.service import execute_question, load_safe_history

os.environ["KNOWLEDGE_AGENT_SESSION_SECRET"] = "test-only-secret-with-enough-entropy-for-hs256"


class FakeHarness:
    def run(self, context, question, history=None):
        return AnswerResult(
            status="answered", text="上限500元。",
            citations=[Evidence("chunk", "hotel", "v1", "差旅制度", "上限500元。", 0.9)],
            search_calls=1, trace=["plan", "retrieve", "generate", "validate"],
        )


def test_question_records_run_and_source_rechecks_permission() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add_all([
        User(id="alice", tenant_id="acme", username="alice", password_hash=hash_password("secret")),
        Conversation(id="chat", user_id="alice", tenant_id="acme", title="问答"),
        Document(id="hotel", tenant_id="acme", title="差旅制度", current_version_id="v1"),
        DocumentVersion(id="v1", document_id="hotel", number=1, status="published", body="上限500元。"),
        DocumentGrant(document_id="hotel", user_id="alice"),
        Chunk(id="chunk", version_id="v1", ordinal=0, content="上限500元。", embedding_version="test"),
    ])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_question_harness] = lambda: FakeHarness()
    client = TestClient(app)
    try:
        token = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop"
        }).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        response = client.post("/api/questions", headers=headers, json={
            "conversation_id": "chat", "question": "住宿上限？", "request_id": "replay-test"})
        assert response.status_code == 200
        assert response.json()["citations"][0]["chunk_id"] == "chunk"
        assert db.get(Run, response.json()["run_id"]).status == "answered"
        current = client.get("/api/conversations/chat/messages", headers=headers).json()
        assert current[-1]["sources"][0]["title"] == "差旅制度"
        first = client.post(f"/api/runs/{response.json()['run_id']}/feedback", headers=headers,
                            json={"useful": True})
        second = client.post(f"/api/runs/{response.json()['run_id']}/feedback", headers=headers,
                             json={"useful": False})
        assert first.json()["id"] == second.json()["id"]
        from app.db.models import Feedback
        assert db.query(Feedback).count() == 1
        assert db.query(Feedback).first().useful is False
        assert client.get("/api/sources/chunk", headers=headers).status_code == 200
        db.get(DocumentVersion, "v1").status = "revoked"
        db.commit()
        replay = client.post("/api/questions", headers=headers, json={
            "conversation_id": "chat", "question": "住宿上限？", "request_id": "replay-test"})
        assert replay.status_code == 200
        assert replay.json()["citations"] == []
        assert replay.json()["status"] == "insufficient_evidence"
        assert client.get("/api/sources/chunk", headers=headers).status_code == 404
        history = client.get("/api/conversations/chat/messages", headers=headers).json()
        assert history[-1]["role"] == "assistant"
        assert history[-1]["content"] == "历史回答所引用的资料已不可访问。"
        assert history[-1]["citations"] == []
        page = client.get("/api/conversations/chat/messages?limit=1", headers=headers).json()
        assert len(page) == 1
        older = client.get(f"/api/conversations/chat/messages?limit=1&before={page[0]['id']}",
                           headers=headers).json()
        assert len(older) == 1 and older[0]["role"] == "user"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_question_rejects_another_users_conversation() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add_all([
        User(id="alice", tenant_id="acme", username="alice", password_hash=hash_password("secret")),
        User(id="bob", tenant_id="acme", username="bob", password_hash=hash_password("secret")),
        Conversation(id="chat", user_id="bob", tenant_id="acme", title="Bob"),
    ])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_question_harness] = lambda: FakeHarness()
    client = TestClient(app)
    try:
        token = client.post("/api/auth/login", json={
            "tenant_id": "acme", "username": "alice", "password": "secret", "client": "desktop"
        }).json()["access_token"]
        response = client.post("/api/questions", headers={"Authorization": f"Bearer {token}"},
                               json={"conversation_id": "chat", "question": "住宿上限？"})
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_history_excludes_revoked_answer_and_other_conversation() -> None:
    from app.db.models import Message
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            User(id="alice", tenant_id="acme", username="alice", password_hash="x"),
            Conversation(id="mine", user_id="alice", tenant_id="acme", title="Mine"),
            Conversation(id="other", user_id="alice", tenant_id="acme", title="Other"),
            Document(id="doc", tenant_id="acme", title="Policy", current_version_id="v1"),
            DocumentVersion(id="v1", document_id="doc", number=1, status="revoked", body="secret"),
            Chunk(id="secret", version_id="v1", ordinal=0, content="secret", embedding_version="v1"),
            Message(id="1", conversation_id="mine", role="user", content="What policy?", citations=[]),
            Message(id="2", conversation_id="mine", role="assistant", content="secret answer", citations=["secret"]),
            Message(id="3", conversation_id="other", role="user", content="other conversation", citations=[]),
        ])
        db.commit()
        history = load_safe_history(db, "alice", "acme", "mine")
        assert [item["content"] for item in history] == ["What policy?"]
        db.get(DocumentVersion, "v1").status = "published"
        db.add(DocumentGrant(document_id="doc", user_id="alice"))
        db.commit()
        history = load_safe_history(db, "alice", "acme", "mine")
        assert history[-1]["sources"] == [{"chunk_id": "secret", "title": "Policy"}]


def test_model_phase_does_not_hold_database_transaction() -> None:
    from app.auth.service import Principal
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([User(id="alice", tenant_id="acme", username="alice", password_hash="x"),
                    Conversation(id="chat", user_id="alice", tenant_id="acme", title="问答")])
        db.commit()

        class SlowModelHarness:
            def run(self, context, question, history):
                assert db.in_transaction() is False
                return AnswerResult("insufficient_evidence", "无资料", [], 0,
                                    ["plan", "generate", "validate"])

        result = execute_question(db, Principal("alice", "acme"), "chat", "问题", SlowModelHarness())
        assert result["status"] == "insufficient_evidence"


def test_repeated_request_id_replays_one_run_and_one_message_pair() -> None:
    from app.auth.service import Principal
    from app.db.models import Message
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([User(id="alice", tenant_id="acme", username="alice", password_hash="x"),
                    Conversation(id="chat", user_id="alice", tenant_id="acme", title="问答")])
        db.commit()
        calls = 0

        class CountingHarness:
            def run(self, context, question, history):
                nonlocal calls
                calls += 1
                return AnswerResult("insufficient_evidence", "无资料", [], 0,
                                    ["plan", "generate", "validate"])

        first = execute_question(db, Principal("alice", "acme"), "chat", "问题",
                                 CountingHarness(), request_id="request-1")
        replay = execute_question(db, Principal("alice", "acme"), "chat", "问题",
                                  CountingHarness(), request_id="request-1")
        assert replay == first
        assert calls == 1
        assert db.query(Run).count() == 1
        assert db.query(Message).count() == 2


def test_question_replay_distinguishes_running_and_failed_requests() -> None:
    from app.auth.service import Principal

    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    principal = Principal("alice", "acme")
    with Session(engine) as db:
        db.add_all([User(id="alice", tenant_id="acme", username="alice", password_hash="x"),
                    Conversation(id="chat", user_id="alice", tenant_id="acme", title="问答")])
        db.commit()

        class TimeoutHarness:
            def run(self, context, question, history):
                with pytest.raises(HTTPException) as running:
                    execute_question(db, principal, "chat", question, self, "attempt-1")
                assert running.value.status_code == 409
                assert running.value.detail == "request_in_progress"
                assert running.value.headers == {"Retry-After": "1"}
                raise TimeoutError()

        with pytest.raises(HTTPException) as timeout:
            execute_question(db, principal, "chat", "问题", TimeoutHarness(), "attempt-1")
        assert timeout.value.status_code == 503
        assert timeout.value.detail == "deadline_exceeded"

        with pytest.raises(HTTPException) as failed:
            execute_question(db, principal, "chat", "问题", TimeoutHarness(), "attempt-1")
        assert failed.value.status_code == 409
        assert failed.value.detail == "previous_request_failed"
        assert failed.value.headers is None


def test_slow_models_can_overlap_with_one_database_connection(tmp_path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.auth.service import Principal

    engine = create_engine(f"sqlite:///{tmp_path / 'qa.sqlite'}", pool_size=1, max_overflow=0,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([User(id="alice", tenant_id="acme", username="alice", password_hash="x"),
                    Conversation(id="chat", user_id="alice", tenant_id="acme", title="问答")])
        db.commit()
    barrier = Barrier(2, timeout=3)

    def ask(number: int) -> dict:
        with Session(engine) as db:
            class SlowHarness:
                def run(self, context, question, history):
                    assert not db.in_transaction()
                    barrier.wait()
                    return AnswerResult("insufficient_evidence", "无资料", [], 0, ["plan"])

            return execute_question(db, Principal("alice", "acme"), "chat", f"问题{number}",
                                    SlowHarness(), request_id=f"concurrent-{number}")

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(ask, (1, 2)))
    assert [item["status"] for item in results] == ["insufficient_evidence"] * 2
