import os
from collections.abc import Iterator
from typing import Protocol
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, DocumentVersion

COLLECTION = os.getenv("QDRANT_COLLECTION", "knowledge")


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


def ensure_payload_indexes(client: QdrantClient) -> None:
    """Add indexes to new and pre-existing server collections."""
    if not client.collection_exists(COLLECTION):
        return
    schema = client.get_collection(COLLECTION).payload_schema or {}
    for field in ("tenant_id", "document_id"):
        if field not in schema:
            client.create_payload_index(COLLECTION, field_name=field,
                                        field_schema=models.PayloadSchemaType.KEYWORD)


def split_text(body: str, size: int = 500, overlap: int = 50) -> Iterator[str]:
    text = body.strip()
    for start in range(0, len(text), size - overlap):
        piece = text[start:start + size]
        if piece:
            yield piece
        if start + size >= len(text):
            break


def _tenant_points(client: QdrantClient, tenant_id: str) -> dict[str, dict]:
    if not client.collection_exists(COLLECTION):
        return {}
    result: dict[str, dict] = {}
    offset = None
    tenant_filter = models.Filter(must=[models.FieldCondition(
        key="tenant_id", match=models.MatchValue(value=tenant_id)
    )])
    while True:
        points, offset = client.scroll(COLLECTION, scroll_filter=tenant_filter, limit=256,
                                       offset=offset, with_payload=True, with_vectors=False)
        for point in points:
            result[str(point.id)] = point.payload or {}
        if offset is None:
            return result


def build_index(
    db: Session, client: QdrantClient, embedder: Embedder, tenant_id: str,
    embedding_version: str,
) -> int:
    documents = db.scalars(select(Document).where(Document.tenant_id == tenant_id)).all()
    existing = _tenant_points(client, tenant_id)
    desired: set[str] = set()
    to_embed: list[tuple[Chunk, Document, DocumentVersion]] = []
    for document in documents:
        if not document.current_version_id:
            continue
        version = db.get(DocumentVersion, document.current_version_id)
        if not version or version.status != "published":
            continue
        for ordinal, content in enumerate(split_text(version.body)):
            chunk_id = str(uuid5(NAMESPACE_URL, f"{tenant_id}/{version.id}/{ordinal}/{content}"))
            desired.add(chunk_id)
            chunk = db.get(Chunk, chunk_id)
            if chunk is None:
                chunk = Chunk(id=chunk_id, version_id=version.id, ordinal=ordinal,
                              content=content, embedding_version=embedding_version)
                db.add(chunk)
            if chunk.embedding_version != embedding_version:
                chunk.embedding_version = embedding_version
            if chunk_id not in existing or existing[chunk_id].get("embedding_version") != embedding_version:
                to_embed.append((chunk, document, version))

    if to_embed:
        vectors = embedder.embed_documents([chunk.content for chunk, _, _ in to_embed])
        if client.collection_exists(COLLECTION):
            current_size = client.get_collection(COLLECTION).config.params.vectors.size
            if current_size != len(vectors[0]):
                db.rollback()
                raise ValueError("embedding dimension changed; create a new collection and rebuild before switching")
        else:
            client.create_collection(COLLECTION, vectors_config=models.VectorParams(
                size=len(vectors[0]), distance=models.Distance.COSINE
            ))
        client.upsert(COLLECTION, points=[
            models.PointStruct(id=chunk.id, vector=vector, payload={
                "tenant_id": tenant_id, "document_id": document.id,
                "version_id": version.id, "chunk_id": chunk.id,
                "embedding_version": embedding_version,
            })
            for (chunk, document, version), vector in zip(to_embed, vectors, strict=True)
        ])
    stale = list(set(existing) - desired)
    if stale:
        client.delete(COLLECTION, points_selector=models.PointIdsList(points=stale))
    ensure_payload_indexes(client)
    stale_chunks = db.scalars(
        select(Chunk.id).join(DocumentVersion, Chunk.version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(Document.tenant_id == tenant_id, ~Chunk.id.in_(desired))
    ).all()
    if stale_chunks:
        db.execute(delete(Chunk).where(Chunk.id.in_(stale_chunks)))
    db.commit()
    return len(to_embed)
