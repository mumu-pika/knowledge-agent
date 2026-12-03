"""Reproduce sparse-ACL recall and SQL/latency comparisons without model services."""

import json
import statistics
import time

from qdrant_client import QdrantClient, models
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Document, DocumentGrant, DocumentVersion, User
from app.knowledge.indexer import build_index
from app.knowledge.repository import can_read_version
from app.knowledge.retriever import search


class Embedder:
    def embed_query(self, text: str) -> list[float]:
        return [float("secret" in text), float("hotel" in text), 1.0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


def main() -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    qdrant = QdrantClient(":memory:")
    embedder = Embedder()
    with Session(engine) as db:
        db.add(User(id="alice", tenant_id="bench", username="alice", password_hash="unused"))
        for number in range(101):
            document_id = f"doc-{number}"
            db.add(Document(id=document_id, tenant_id="bench", title=document_id,
                            current_version_id=f"{document_id}-v1"))
            db.flush()
            db.add(DocumentVersion(id=f"{document_id}-v1", document_id=document_id,
                                   number=1, status="published",
                                   body="hotel" if number == 100 else "secret hotel"))
        db.add(DocumentGrant(document_id="doc-100", user_id="alice"))
        db.commit()
        build_index(db, qdrant, embedder, "bench", "bench-v1")

        query_count = 0

        def count_sql(*_args) -> None:
            nonlocal query_count
            query_count += 1

        event.listen(engine, "before_cursor_execute", count_sql)

        def legacy() -> list[str]:
            query_filter = models.Filter(must=[models.FieldCondition(
                key="tenant_id", match=models.MatchValue(value="bench"))])
            points = qdrant.query_points("knowledge", query=embedder.embed_query("secret hotel"),
                                         query_filter=query_filter, limit=4, with_payload=True).points
            return [point.payload["document_id"] for point in points
                    if can_read_version(db, "alice", "bench", point.payload["version_id"])]

        def measured(name, operation) -> dict:
            nonlocal query_count
            latencies = []
            counts = []
            returned = []
            for _ in range(20):
                db.expire_all()
                db.rollback()
                query_count = 0
                started = time.perf_counter()
                returned = operation()
                latencies.append(round((time.perf_counter() - started) * 1000, 3))
                counts.append(query_count)
            return {"strategy": name, "expected_document_recall": int("doc-100" in returned),
                    "median_latency_ms": statistics.median(latencies),
                    "median_sql_queries": statistics.median(counts)}

        print(json.dumps({"unauthorized_documents": 100, "authorized_documents": 1,
                          "repetitions": 20, "results": [
                              measured("legacy_post_filter_top4", legacy),
                              measured("acl_prefilter_and_pg_recheck", lambda: [
                                  item.document_id for item in search(
                                      db, qdrant, embedder, "alice", "bench", "secret hotel", 1)]),
                          ]}, indent=2))


if __name__ == "__main__":
    main()
