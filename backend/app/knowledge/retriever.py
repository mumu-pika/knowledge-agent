from dataclasses import dataclass

from qdrant_client import QdrantClient, models
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, DocumentVersion
from app.knowledge.indexer import COLLECTION, Embedder
from app.knowledge.repository import readable_document_ids


@dataclass(frozen=True)
class Evidence:
    chunk_id: str
    document_id: str
    version_id: str
    title: str
    content: str
    score: float


def search(
    db: Session, client: QdrantClient, embedder: Embedder,
    user_id: str, tenant_id: str, query: str, limit: int = 5,
) -> list[Evidence]:
    """Search using a read-only session; close read transactions before network calls."""
    if not client.collection_exists(COLLECTION):
        return []
    allowed = readable_document_ids(db, user_id, tenant_id)
    db.rollback()
    if not allowed:
        return []
    conditions = [models.FieldCondition(
        key="tenant_id", match=models.MatchValue(value=tenant_id)
    )]
    if len(allowed) <= 256:
        conditions.append(models.FieldCondition(
            key="document_id", match=models.MatchAny(any=sorted(allowed))))
    tenant_filter = models.Filter(must=conditions)
    vector = embedder.embed_query(query)
    evidence: list[Evidence] = []
    window = max(limit * 4, 20)
    seen: set[str] = set()
    while len(evidence) < limit:
        db.rollback()
        hits = client.query_points(
            COLLECTION, query=vector, query_filter=tenant_filter,
            limit=window, with_payload=True,
        ).points
        for hit in hits:
            payload = hit.payload or {}
            chunk_id = payload.get("chunk_id")
            if not chunk_id or chunk_id in seen:
                continue
            seen.add(chunk_id)
            chunk = db.get(Chunk, chunk_id)
            if not chunk or chunk.version_id != payload.get("version_id"):
                continue
            version = db.get(DocumentVersion, chunk.version_id)
            document = db.get(Document, payload.get("document_id"))
            if (not version or version.status != "published" or not document
                    or document.id != version.document_id or document.tenant_id != tenant_id
                    or document.current_version_id != version.id or document.id not in allowed):
                continue
            evidence.append(Evidence(
                chunk_id=chunk.id, document_id=document.id, version_id=chunk.version_id,
                title=document.title, content=chunk.content, score=float(hit.score),
            ))
            if len(evidence) >= limit:
                break
        if len(hits) < window or window >= 512:
            break
        window = min(window * 2, 512)
    db.expire_all()
    latest_allowed = readable_document_ids(db, user_id, tenant_id)
    return [item for item in evidence if item.document_id in latest_allowed
            and (document := db.get(Document, item.document_id)) is not None
            and document.current_version_id == item.version_id
            and (version := db.get(DocumentVersion, item.version_id)) is not None
            and version.status == "published"]
