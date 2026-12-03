import os
from functools import lru_cache
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.contracts import AnswerResponse, FeedbackResponse, MessageResponse, SourceResponse
from app.auth.service import Principal, resolve_principal
from app.db.models import Chunk, Conversation, Document, DocumentVersion, Feedback, Message, Run
from app.db.session import get_db
from app.harness.agent import LangChainEvidenceAgent
from app.harness.context import RunContext
from app.harness.graph import QuestionHarness
from app.knowledge.repository import can_read_version
from app.knowledge.retriever import Evidence, search
from app.models.gateway import LocalModelGateway
from app.qa.service import execute_question

router = APIRouter(prefix="/api", tags=["qa"])


@lru_cache
def get_models() -> LocalModelGateway:
    return LocalModelGateway.from_env()


@lru_cache
def get_qdrant() -> QdrantClient:
    url = os.getenv("QDRANT_URL", "")
    if not url:
        raise RuntimeError("QDRANT_URL is required")
    return QdrantClient(url=url)


class DatabaseRetriever:
    def __init__(self, db: Session, qdrant: QdrantClient, models: LocalModelGateway) -> None:
        self.db = db
        self.qdrant = qdrant
        self.models = models

    def search(self, context: RunContext, query: str) -> list[Evidence]:
        try:
            return search(self.db, self.qdrant, self.models,
                          context.user_id, context.tenant_id, query)
        finally:
            self.db.rollback()  # Do not hold a connection during the next LLM call.


def get_question_harness(db: Session = Depends(get_db)) -> QuestionHarness:
    model = get_models()
    retriever = DatabaseRetriever(db, get_qdrant(), model)
    return QuestionHarness(
        planner=model, retriever=retriever, answerer=model,
        can_read=lambda context, item: _check_and_release(db, context.user_id,
                                                          context.tenant_id, item.version_id),
        evidence_agent=LangChainEvidenceAgent(model.chat, retriever),
    )


class QuestionRequest(BaseModel):
    conversation_id: str
    question: str = Field(min_length=1, max_length=4000)
    request_id: str | None = Field(default=None, min_length=1, max_length=64)


def _conversation(db: Session, principal: Principal, conversation_id: str) -> Conversation:
    item = db.get(Conversation, conversation_id)
    if not item or item.user_id != principal.user_id or item.tenant_id != principal.tenant_id:
        raise HTTPException(404, "conversation not found")
    return item


def _check_and_release(db: Session, user_id: str, tenant_id: str, version_id: str) -> bool:
    try:
        db.expire_all()
        return can_read_version(db, user_id, tenant_id, version_id)
    finally:
        db.rollback()


@router.post("/questions", response_model=AnswerResponse)
def ask_question(
    payload: QuestionRequest,
    principal: Principal = Depends(resolve_principal),
    db: Session = Depends(get_db),
    harness: QuestionHarness = Depends(get_question_harness),
) -> dict:
    return execute_question(db, principal, payload.conversation_id, payload.question,
                            harness, request_id=payload.request_id)


@router.get("/sources/{chunk_id}", response_model=SourceResponse)
def read_source(
    chunk_id: str, principal: Principal = Depends(resolve_principal), db: Session = Depends(get_db),
) -> dict:
    chunk = db.get(Chunk, chunk_id)
    if not chunk or not can_read_version(db, principal.user_id, principal.tenant_id, chunk.version_id):
        raise HTTPException(404, "source not found")
    from app.db.models import DocumentVersion
    version = db.get(DocumentVersion, chunk.version_id)
    document = db.get(Document, version.document_id)
    return {"chunk_id": chunk.id, "document_id": document.id, "version_id": version.id,
            "title": document.title, "content": chunk.content, "ordinal": chunk.ordinal}


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
def conversation_messages(
    conversation_id: str, principal: Principal = Depends(resolve_principal),
    db: Session = Depends(get_db), limit: int = Query(50, ge=1, le=100),
    before: str | None = None,
) -> list[dict]:
    _conversation(db, principal, conversation_id)
    statement = select(Message).where(Message.conversation_id == conversation_id)
    if before:
        anchor = db.get(Message, before)
        if not anchor or anchor.conversation_id != conversation_id:
            raise HTTPException(404, "message not found")
        statement = statement.where(or_(Message.created_at < anchor.created_at,
                                        and_(Message.created_at == anchor.created_at,
                                             Message.id < anchor.id)))
    messages = list(reversed(db.scalars(statement.order_by(Message.created_at.desc(),
                                                          Message.id.desc()).limit(limit)).all()))
    all_ids = {chunk_id for item in messages for chunk_id in (item.citations or [])}
    chunks = {item.id: item for item in db.scalars(
        select(Chunk).where(Chunk.id.in_(all_ids))).all()} if all_ids else {}
    versions = {item.id: item for item in db.scalars(select(DocumentVersion).where(
        DocumentVersion.id.in_({item.version_id for item in chunks.values()}))).all()} if chunks else {}
    documents = {item.id: item for item in db.scalars(select(Document).where(
        Document.id.in_({item.document_id for item in versions.values()}))).all()} if versions else {}
    from app.knowledge.repository import readable_document_ids
    allowed = readable_document_ids(db, principal.user_id, principal.tenant_id)
    output = []
    for item in messages:
        citation_ids = item.citations or []
        visible = item.role != "assistant" or all(
            (chunk := chunks.get(chunk_id)) is not None
            and (version := versions.get(chunk.version_id)) is not None
            and (document := documents.get(version.document_id)) is not None
            and document.id in allowed and document.current_version_id == version.id
            and version.status == "published"
            for chunk_id in citation_ids
        )
        sources = [{"chunk_id": chunk_id, "document_id": documents[versions[chunks[chunk_id].version_id].document_id].id,
                    "version_id": chunks[chunk_id].version_id,
                    "title": documents[versions[chunks[chunk_id].version_id].document_id].title}
                   for chunk_id in citation_ids] if visible and item.role == "assistant" else []
        output.append({
            "id": item.id, "role": item.role,
            "content": item.content if visible else "历史回答所引用的资料已不可访问。",
            "citations": citation_ids if visible else [],
            "sources": sources,
        })
    return output


class FeedbackRequest(BaseModel):
    useful: bool


@router.post("/runs/{run_id}/feedback", status_code=201, response_model=FeedbackResponse)
def submit_feedback(
    run_id: str, payload: FeedbackRequest,
    principal: Principal = Depends(resolve_principal), db: Session = Depends(get_db),
) -> dict[str, str]:
    run = db.get(Run, run_id)
    if not run or run.user_id != principal.user_id:
        raise HTTPException(404, "run not found")
    item = db.scalar(select(Feedback).where(Feedback.run_id == run_id,
                                           Feedback.user_id == principal.user_id))
    if item is None:
        item = Feedback(id=str(uuid4()), run_id=run_id, user_id=principal.user_id,
                        useful=payload.useful)
        db.add(item)
    else:
        item.useful = payload.useful
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        item = db.scalar(select(Feedback).where(Feedback.run_id == run_id,
                                               Feedback.user_id == principal.user_id))
        if item is None:
            raise
        item.useful = payload.useful
        db.commit()
    return {"id": item.id}
