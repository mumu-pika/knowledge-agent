from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import (
    Base,
    Chunk,
    Document,
    DocumentGrant,
    DocumentVersion,
    Group,
    Membership,
    User,
)
from app.knowledge.indexer import build_index
from app.knowledge.retriever import search


class FakeEmbedder:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return [float("住宿" in text), float("机密" in text), 1.0]


def setup() -> tuple[Session, QdrantClient, FakeEmbedder]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    db.add_all([
        User(id="alice", tenant_id="acme", username="alice", password_hash="unused"),
        User(id="bob", tenant_id="acme", username="bob", password_hash="unused"),
        Group(id="hr", tenant_id="acme", name="HR"),
        Membership(user_id="alice", group_id="hr"),
        Document(id="hotel", tenant_id="acme", title="差旅制度", current_version_id="hotel-v1"),
        DocumentVersion(id="hotel-v1", document_id="hotel", number=1, status="published", body="住宿上限为500元。"),
        DocumentGrant(document_id="hotel", group_id="hr"),
    ])
    db.commit()
    return db, QdrantClient(":memory:"), FakeEmbedder()


def test_index_is_idempotent_and_retrieval_rechecks_database_acl() -> None:
    db, qdrant, embedder = setup()
    try:
        assert build_index(db, qdrant, embedder, "acme", "fake-v1") == 1
        assert build_index(db, qdrant, embedder, "acme", "fake-v1") == 0
        assert qdrant.count("knowledge").count == 1
        assert [item.document_id for item in search(db, qdrant, embedder, "alice", "acme", "住宿", 5)] == ["hotel"]
        assert search(db, qdrant, embedder, "bob", "acme", "住宿", 5) == []
        db.get(DocumentVersion, "hotel-v1").status = "revoked"
        db.commit()
        assert search(db, qdrant, embedder, "alice", "acme", "住宿", 5) == []
        assert build_index(db, qdrant, embedder, "acme", "fake-v1") == 0
        assert qdrant.count("knowledge").count == 0
        assert db.query(Chunk).count() == 0
    finally:
        db.close()
        qdrant.close()


def test_embedding_dimension_change_requires_new_collection() -> None:
    import pytest
    db, qdrant, embedder = setup()
    try:
        build_index(db, qdrant, embedder, "acme", "fake-v1")

        class NewEmbedder(FakeEmbedder):
            def embed_documents(self, texts):
                return [super().embed_query(text) + [0.0] for text in texts]

        with pytest.raises(ValueError, match="dimension"):
            build_index(db, qdrant, NewEmbedder(), "acme", "fake-v2")
    finally:
        db.close()
        qdrant.close()


def test_sparse_acl_retrieval_finds_authorized_document() -> None:
    db, qdrant, embedder = setup()
    try:
        for n in range(30):
            db.add(Document(id=f"secret-{n}", tenant_id="acme", title="机密",
                            current_version_id=f"secret-v{n}"))
            db.flush()
            db.add(DocumentVersion(id=f"secret-v{n}", document_id=f"secret-{n}", number=1,
                                   status="published", body="机密 住宿上限为500元。"))
        db.commit()
        build_index(db, qdrant, embedder, "acme", "fake-v1")
        assert [item.document_id for item in search(db, qdrant, embedder,
                                                     "alice", "acme", "机密", 1)] == ["hotel"]
    finally:
        db.close()
        qdrant.close()


def test_retrieval_releases_database_transaction_during_remote_calls() -> None:
    db, qdrant, embedder = setup()
    try:
        build_index(db, qdrant, embedder, "acme", "fake-v1")

        class CheckingEmbedder(FakeEmbedder):
            def embed_query(self, text: str) -> list[float]:
                assert not db.in_transaction(), "embedding call holds a database transaction"
                return super().embed_query(text)

        class CheckingQdrant:
            def __getattr__(self, name):
                return getattr(qdrant, name)

            def query_points(self, *args, **kwargs):
                assert not db.in_transaction(), "Qdrant call holds a database transaction"
                return qdrant.query_points(*args, **kwargs)

        assert [item.document_id for item in search(
            db, CheckingQdrant(), CheckingEmbedder(), "alice", "acme", "住宿", 5
        )] == ["hotel"]
    finally:
        db.close()
        qdrant.close()
