from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, DocumentGrant, DocumentVersion, Group, Membership, User


def get_published_version(db: Session, document_id: str) -> DocumentVersion | None:
    document = db.get(Document, document_id)
    if not document or not document.current_version_id:
        return None
    version = db.get(DocumentVersion, document.current_version_id)
    return version if version and version.status == "published" else None


def _authorized_document_ids(db: Session, user_id: str, tenant_id: str) -> set[str]:
    user = db.get(User, user_id)
    if not user or not user.active or user.tenant_id != tenant_id:
        return set()
    group_ids = db.scalars(
        select(Group.id)
        .join(Membership, Membership.group_id == Group.id)
        .where(Membership.user_id == user_id, Group.tenant_id == tenant_id)
    ).all()
    grants = db.scalars(
        select(DocumentGrant).where(
            or_(DocumentGrant.user_id == user_id, DocumentGrant.group_id.in_(group_ids))
        )
    ).all()
    return {grant.document_id for grant in grants}


def readable_document_ids(db: Session, user_id: str, tenant_id: str) -> set[str]:
    """Compute this principal's currently published document IDs in one batch."""
    granted = _authorized_document_ids(db, user_id, tenant_id)
    if not granted:
        return set()
    return set(db.scalars(
        select(Document.id).join(DocumentVersion,
                                 Document.current_version_id == DocumentVersion.id)
        .where(Document.tenant_id == tenant_id, Document.id.in_(granted),
               DocumentVersion.status == "published")
    ).all())


def can_read_version(db: Session, user_id: str, tenant_id: str, version_id: str) -> bool:
    version = db.get(DocumentVersion, version_id)
    if not version or version.status != "published":
        return False
    document = db.get(Document, version.document_id)
    return bool(
        document
        and document.tenant_id == tenant_id
        and document.current_version_id == version_id
        and document.id in _authorized_document_ids(db, user_id, tenant_id)
    )


def list_readable_documents(db: Session, user_id: str, tenant_id: str) -> list[Document]:
    allowed = readable_document_ids(db, user_id, tenant_id)
    return [
        document
        for document in db.scalars(
            select(Document).where(Document.tenant_id == tenant_id, Document.id.in_(allowed))
        ).all()
        if get_published_version(db, document.id)
    ]


def get_chunks_by_ids(db: Session, chunk_ids: list[str]) -> list[Chunk]:
    return list(db.scalars(select(Chunk).where(Chunk.id.in_(chunk_ids))).all())
