import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api import qa
from app.auth.service import hash_password
from app.db.models import Base, Chunk, Document, DocumentGrant, DocumentVersion, User
from app.db.session import get_db, session_factory
from app.knowledge.indexer import build_index
from app.main import app
from app.models.gateway import LocalModelGateway


class PrivateModelHandler(BaseHTTPRequestHandler):
    citation_id = ""

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/v1/embeddings":
            texts = payload["input"]
            result = {"object": "list", "model": "local-embedding", "data": [
                {"object": "embedding", "index": i, "embedding": [1.0, 0.0, 0.0]}
                for i, _ in enumerate(texts)
            ], "usage": {"prompt_tokens": 1, "total_tokens": 1}}
        elif self.path == "/v1/chat/completions":
            last = payload["messages"][-1]["content"]
            content = (json.dumps({"text": "The limit is 500 CNY per night.",
                                   "citation_ids": [self.citation_id]})
                       if '"evidence"' in last else json.dumps({"mode": "simple", "queries": ["hotel limit"]}))
            result = {"id": "local-test", "object": "chat.completion", "created": 1,
                      "model": "local-chat", "choices": [{"index": 0,
                      "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                      "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        else:
            self.send_error(404)
            return
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


def test_private_model_to_answer_and_revocation(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), PrivateModelHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}/v1"
    for name, value in {
        "LLM_BASE_URL": base_url, "EMBEDDING_BASE_URL": base_url,
        "LLM_MODEL": "local-chat", "EMBEDDING_MODEL": "local-embedding",
        "KNOWLEDGE_AGENT_SESSION_SECRET": "test-private-model-secret-with-enough-length",
        "DATABASE_URL": "sqlite://",
    }.items():
        monkeypatch.setenv(name, value)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    qdrant = QdrantClient(":memory:")
    try:
        user = User(id="alice", tenant_id="acme", username="alice", password_hash=hash_password("secret"))
        document = Document(id="travel", tenant_id="acme", title="Travel policy", current_version_id="v1")
        db.add_all([user, document])
        db.flush()
        db.add_all([
            DocumentVersion(id="v1", document_id="travel", number=1, status="published",
                            body="Hotel reimbursement limit is 500 CNY per night."),
            DocumentGrant(document_id="travel", user_id="alice"),
        ])
        db.commit()
        model = LocalModelGateway.from_env()
        assert build_index(db, qdrant, model, "acme", "local-test") == 1
        PrivateModelHandler.citation_id = db.scalar(select(Chunk.id))
        app.dependency_overrides[get_db] = lambda: db
        monkeypatch.setattr(qa, "get_qdrant", lambda: qdrant)
        qa.get_models.cache_clear()
        session_factory.cache_clear()
        client = TestClient(app)
        assert client.get("/health/ready").status_code == 200
        token = client.post("/api/auth/login", json={"tenant_id": "acme", "username": "alice",
                                                      "password": "secret", "client": "desktop"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        conversation = client.post("/api/conversations", headers=headers, json={"title": "Travel"}).json()
        answer = client.post("/api/questions", headers=headers, json={
            "conversation_id": conversation["id"], "question": "What is the hotel limit?"
        })
        assert answer.status_code == 200
        assert answer.json()["status"] == "answered"
        assert answer.json()["citations"][0]["chunk_id"] == PrivateModelHandler.citation_id
        source = client.get(f"/api/sources/{PrivateModelHandler.citation_id}", headers=headers)
        assert source.status_code == 200
        db.get(DocumentVersion, "v1").status = "revoked"
        db.commit()
        history = client.get(f"/api/conversations/{conversation['id']}/messages", headers=headers).json()
        assert history[-1]["content"] == "历史回答所引用的资料已不可访问。"
    finally:
        app.dependency_overrides.clear()
        qa.get_models.cache_clear()
        session_factory.cache_clear()
        qdrant.close()
        db.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
