from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Document, DocumentGrant, DocumentVersion, Group, Membership, User
from app.knowledge.repository import can_read_version, list_readable_documents


def make_session() -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return Session(engine)


def test_group_grant_cannot_cross_tenant_or_read_revoked_version() -> None:
    with make_session() as db:
        db.add_all([
            User(id="alice", tenant_id="acme", username="alice", password_hash="unused"),
            User(id="bob", tenant_id="other", username="bob", password_hash="unused"),
            Group(id="hr", tenant_id="acme", name="HR"),
            Membership(user_id="alice", group_id="hr"),
            Document(id="policy", tenant_id="acme", title="差旅制度", current_version_id="v2"),
            DocumentVersion(id="v1", document_id="policy", number=1, status="revoked", body="旧规定"),
            DocumentVersion(id="v2", document_id="policy", number=2, status="published", body="新规定"),
            DocumentGrant(document_id="policy", group_id="hr"),
        ])
        db.commit()

        assert can_read_version(db, "alice", "acme", "v2") is True
        assert can_read_version(db, "alice", "acme", "v1") is False
        assert can_read_version(db, "bob", "other", "v2") is False
        assert [item.id for item in list_readable_documents(db, "alice", "acme")] == ["policy"]
        assert list_readable_documents(db, "bob", "other") == []


def test_revocation_takes_effect_without_rebuilding_vector_index() -> None:
    with make_session() as db:
        db.add_all([
            User(id="alice", tenant_id="acme", username="alice", password_hash="unused"),
            Group(id="hr", tenant_id="acme", name="HR"),
            Membership(user_id="alice", group_id="hr"),
            Document(id="policy", tenant_id="acme", title="差旅制度", current_version_id="v1"),
            DocumentVersion(id="v1", document_id="policy", number=1, status="published", body="规定"),
            DocumentGrant(document_id="policy", group_id="hr"),
        ])
        db.commit()
        assert can_read_version(db, "alice", "acme", "v1") is True
        db.get(DocumentVersion, "v1").status = "revoked"
        db.commit()
        assert can_read_version(db, "alice", "acme", "v1") is False
