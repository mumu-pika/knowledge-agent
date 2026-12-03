"""Isolated, deterministic ACL corpus for repeatable evaluation."""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.service import hash_password
from app.db.models import Document, DocumentGrant, DocumentVersion, Group, Membership, User

TENANT = "evaluation"
SNAPSHOT = "enterprise-qa-v1"
DOCUMENTS = (
    ("eval-travel", "Travel policy", "Domestic hotels are reimbursed up to 500 CNY per night. Submit an invoice within 30 days.", ("all",)),
    ("eval-finance", "Finance approval", "Only Finance may approve reimbursements above 2000 CNY.", ("finance",)),
)


def seed_fixture(db: Session) -> None:
    """Create the fixed corpus once; reject partial or altered snapshots."""
    existing = db.scalars(select(Document).where(Document.tenant_id == TENANT)).all()
    if existing:
        expected = {item[0] for item in DOCUMENTS}
        if {item.id for item in existing} != expected:
            raise ValueError("evaluation tenant contains a different document snapshot")
        for document_id, _, body, _ in DOCUMENTS:
            version = db.get(DocumentVersion, f"{document_id}-v1")
            document = db.get(Document, document_id)
            if not version or version.body != body or document.current_version_id != version.id:
                raise ValueError("evaluation document snapshot changed")
        for username in ("alice", "bob"):
            user = db.scalar(select(User).where(User.tenant_id == TENANT, User.username == username))
            if not user or user.id != f"eval-{username}" or not user.active:
                raise ValueError("evaluation user snapshot changed")
        snapshot_digest(db)
        return
    if db.scalars(select(User).where(User.tenant_id == TENANT)).first():
        raise ValueError("evaluation tenant already contains users")
    users = [User(id=f"eval-{name}", tenant_id=TENANT, username=name,
                  password_hash=hash_password("Evaluation123456"), active=True)
             for name in ("alice", "bob")]
    groups = [Group(id=f"eval-{name}", tenant_id=TENANT, name=name)
              for name in ("all", "finance")]
    db.add_all([*users, *groups])
    db.flush()
    db.add_all([Membership(user_id="eval-alice", group_id="eval-all"),
                Membership(user_id="eval-bob", group_id="eval-all"),
                Membership(user_id="eval-alice", group_id="eval-finance")])
    for document_id, title, body, grants in DOCUMENTS:
        version_id = f"{document_id}-v1"
        db.add(Document(id=document_id, tenant_id=TENANT, title=title,
                        current_version_id=version_id))
        db.flush()
        db.add(DocumentVersion(id=version_id, document_id=document_id, number=1,
                               status="published", body=body))
        db.add_all(DocumentGrant(document_id=document_id, group_id=f"eval-{group}")
                   for group in grants)
    db.commit()
    snapshot_digest(db)


def snapshot_digest(db: Session) -> str:
    """Verify all ACL fixtures and return a content digest for reports."""
    users = db.scalars(select(User).where(User.tenant_id == TENANT)).all()
    groups = db.scalars(select(Group).where(Group.tenant_id == TENANT)).all()
    documents = db.scalars(select(Document).where(Document.tenant_id == TENANT)).all()
    memberships = db.scalars(select(Membership).where(
        Membership.user_id.in_([item.id for item in users]))).all()
    grants = db.scalars(select(DocumentGrant).where(
        DocumentGrant.document_id.in_([item.id for item in documents]))).all()
    actual = {
        "users": sorted((item.id, item.username, item.active) for item in users),
        "groups": sorted((item.id, item.name) for item in groups),
        "memberships": sorted((item.user_id, item.group_id) for item in memberships),
        "documents": sorted((item.id, item.title, item.current_version_id,
                             db.get(DocumentVersion, item.current_version_id).status,
                             db.get(DocumentVersion, item.current_version_id).body)
                            for item in documents),
        "grants": sorted((item.document_id, item.group_id, item.user_id) for item in grants),
    }
    expected = {
        "users": [(f"eval-{name}", name, True) for name in ("alice", "bob")],
        "groups": [(f"eval-{name}", name) for name in ("all", "finance")],
        "memberships": sorted((("eval-alice", "eval-all"), ("eval-alice", "eval-finance"),
                               ("eval-bob", "eval-all"))),
        "documents": sorted((document_id, title, f"{document_id}-v1", "published", body)
                            for document_id, title, body, _ in DOCUMENTS),
        "grants": sorted((document_id, f"eval-{group}", None)
                         for document_id, _, _, groups_for_doc in DOCUMENTS
                         for group in groups_for_doc),
    }
    if actual != expected:
        raise ValueError("evaluation ACL or document snapshot changed")
    return hashlib.sha256(json.dumps(actual, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()
