"""Run a question with bounded history and short database transactions."""

import hashlib
import logging
import os
import time
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.service import Principal
from app.db.models import (
    Chunk,
    Conversation,
    Document,
    DocumentVersion,
    Message,
    Run,
    RunStep,
    utc_now,
)
from app.harness.context import RunContext
from app.harness.graph import QuestionHarness
from app.harness.types import AnswerResult
from app.knowledge.repository import can_read_version
from app.models.gateway import ModelOutputInvalid

logger = logging.getLogger(__name__)


def load_safe_history(db: Session, user_id: str, tenant_id: str,
                      conversation_id: str, max_messages: int = 8,
                      max_chars: int = 2400, max_token_bytes: int = 4000) -> list[dict]:
    owner = db.get(Conversation, conversation_id)
    if not owner or owner.user_id != user_id or owner.tenant_id != tenant_id:
        return []
    recent = db.scalars(select(Message).where(Message.conversation_id == conversation_id)
                        .order_by(Message.created_at.desc(), Message.id.desc())
                        .limit(max_messages * 2)).all()
    output: list[dict] = []
    remaining = max_chars
    remaining_bytes = max_token_bytes
    for item in recent:
        if len(output) >= max_messages or remaining <= 0 or remaining_bytes <= 0:
            break
        if item.role == "assistant" and any(
            (chunk := db.get(Chunk, chunk_id)) is None
            or not can_read_version(db, user_id, tenant_id, chunk.version_id)
            for chunk_id in (item.citations or [])
        ):
            continue
        content = item.content[:remaining].encode("utf-8")[:remaining_bytes].decode("utf-8", errors="ignore")
        if content:
            entry: dict = {"role": item.role, "content": content}
            remaining -= len(content)
            remaining_bytes -= len(content.encode("utf-8"))
            if item.role == "assistant":
                sources = []
                for chunk_id in (item.citations or [])[:3]:
                    chunk = db.get(Chunk, chunk_id)
                    version = db.get(DocumentVersion, chunk.version_id)
                    document = db.get(Document, version.document_id)
                    title = document.title[:100]
                    cost = len(title.encode("utf-8")) + len(chunk_id.encode("utf-8"))
                    if cost > remaining_bytes or len(title) > remaining:
                        break
                    sources.append({"chunk_id": chunk_id, "title": title})
                    remaining -= len(title)
                    remaining_bytes -= cost
                entry["sources"] = sources
            output.append(entry)
    return list(reversed(output))


def execute_question(db: Session, principal: Principal, conversation_id: str,
                     question: str, harness: QuestionHarness,
                     request_id: str | None = None) -> dict:
    owner = db.get(Conversation, conversation_id)
    if not owner or owner.user_id != principal.user_id or owner.tenant_id != principal.tenant_id:
        raise HTTPException(404, "conversation not found")
    digest = hashlib.sha256(question.encode("utf-8")).hexdigest()
    if request_id:
        previous = db.scalar(select(Run).where(Run.conversation_id == conversation_id,
                                               Run.request_key == request_id))
        if previous:
            return _replay(db, previous, digest, principal)
    history = load_safe_history(db, principal.user_id, principal.tenant_id, conversation_id)
    db.rollback()  # Release the read transaction before the planner calls a remote model.
    run_id = str(uuid4())
    context = RunContext(run_id=run_id, user_id=principal.user_id,
                         tenant_id=principal.tenant_id, conversation_id=conversation_id,
                         max_search_calls=int(os.getenv("MAX_SEARCH_CALLS", "2")),
                         deadline_monotonic=time.monotonic()
                         + float(os.getenv("QUESTION_RUN_BUDGET_SECONDS", "45")))
    started = time.monotonic()
    started_at = utc_now().isoformat()
    db.add(Run(id=run_id, conversation_id=conversation_id,
               user_id=principal.user_id, policy_version=context.policy_version,
               status="running", request_key=request_id, question_digest=digest))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = db.scalar(select(Run).where(Run.conversation_id == conversation_id,
                                               Run.request_key == request_id))
        if previous is None:
            raise
        return _replay(db, previous, digest, principal)
    try:
        result = harness.run(context, question, history)
    except Exception as error:
        db.rollback()
        if isinstance(error, ModelOutputInvalid):
            code = "model_output_invalid"
        elif isinstance(error, TimeoutError):
            code = "deadline_exceeded"
        else:
            code = "service_unavailable"
        logger.warning("question run failed run_id=%s code=%s type=%s", run_id, code,
                       type(error).__name__)
        run = db.get(Run, run_id)
        if run is None:
            raise HTTPException(404, "conversation not found") from None
        run.status = code
        db.add(RunStep(run_id=run_id, stage="failed", detail={
            "error_code": code, "elapsed_ms": round((time.monotonic() - started) * 1000),
            "started_at": started_at, "ended_at": utc_now().isoformat()}))
        db.commit()
        raise HTTPException(502 if code == "model_output_invalid" else 503,
                            code) from None
    db.expire_all()
    owner = db.get(Conversation, conversation_id)
    if not owner or owner.user_id != principal.user_id or owner.tenant_id != principal.tenant_id:
        raise HTTPException(404, "conversation not found")
    if any(not can_read_version(db, principal.user_id, principal.tenant_id, item.version_id)
           for item in result.citations):
        result = AnswerResult("insufficient_evidence", "当前授权资料不足，无法确认答案。", [],
                              result.search_calls, [*result.trace, "authorization_recheck"])
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "conversation not found")
    run.status = result.status
    response = {
        "run_id": run_id, "status": result.status, "answer": result.text,
        "citations": [{"chunk_id": item.chunk_id, "document_id": item.document_id,
                       "version_id": item.version_id, "title": item.title}
                      for item in result.citations],
    }
    run.response = response
    message_time = utc_now()
    db.add_all([
        Message(id=str(uuid4()), conversation_id=conversation_id, role="user",
                content=question, citations=[], created_at=message_time),
        Message(id=str(uuid4()), conversation_id=conversation_id, role="assistant",
                content=result.text, citations=[item.chunk_id for item in result.citations],
                created_at=message_time + timedelta(microseconds=1)),
    ])
    db.flush()
    events = result.stage_events or [{"stage": stage} for stage in result.trace]
    for event in events:
        stage = event["stage"]
        db.add(RunStep(run_id=run_id, stage=stage, detail={
            "search_calls": result.search_calls,
            "citation_ids": [item.chunk_id for item in result.citations] if stage == "validate" else [],
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            **({"duration_ms": event["duration_ms"]} if "duration_ms" in event else {}),
            **({"started_at": event["started_at"], "ended_at": event["ended_at"]}
               if "started_at" in event else {}),
            **({"termination_reason": event["termination_reason"]}
               if "termination_reason" in event else {}),
        }))
    db.commit()
    return response


def _replay(db: Session, run: Run, digest: str, principal: Principal) -> dict:
    if run.user_id != principal.user_id or run.question_digest != digest:
        raise HTTPException(409, "request id already used")
    if run.response is None:
        if run.status == "running":
            raise HTTPException(409, "request_in_progress", headers={"Retry-After": "1"})
        raise HTTPException(409, "previous_request_failed")
    response = dict(run.response)
    db.expire_all()
    if any(not can_read_version(db, principal.user_id, principal.tenant_id, item["version_id"])
           for item in response["citations"]):
        response.update(status="insufficient_evidence", answer="当前授权资料不足，无法确认答案。",
                        citations=[])
    return response
