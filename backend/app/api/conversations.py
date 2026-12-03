from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from app.api.contracts import ConversationResponse
from app.auth.service import Principal, resolve_principal
from app.db.models import Conversation, Feedback, Message, Run, RunStep
from app.db.session import get_db

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("title cannot be blank")
        return title


def _view(item: Conversation) -> dict[str, str]:
    return {"id": item.id, "title": item.title}


def _owned(db: Session, principal: Principal, conversation_id: str) -> Conversation:
    item = db.get(Conversation, conversation_id)
    if not item or item.user_id != principal.user_id or item.tenant_id != principal.tenant_id:
        raise HTTPException(404, "conversation not found")
    return item


@router.post("", status_code=201, response_model=ConversationResponse)
def create_conversation(
    payload: ConversationCreate,
    principal: Principal = Depends(resolve_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    item = Conversation(id=str(uuid4()), user_id=principal.user_id, tenant_id=principal.tenant_id, title=payload.title)
    db.add(item)
    db.commit()
    return _view(item)


@router.get("", response_model=list[ConversationResponse])
def list_conversations(
    principal: Principal = Depends(resolve_principal), db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=100), before: str | None = None,
) -> list[dict[str, str]]:
    statement = select(Conversation).where(
        Conversation.user_id == principal.user_id, Conversation.tenant_id == principal.tenant_id
    )
    if before:
        anchor = _owned(db, principal, before)
        statement = statement.where(or_(Conversation.created_at < anchor.created_at,
                                        and_(Conversation.created_at == anchor.created_at,
                                             Conversation.id < anchor.id)))
    items = db.scalars(statement.order_by(Conversation.created_at.desc(),
                                          Conversation.id.desc()).limit(limit)).all()
    return [_view(item) for item in items]


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: str,
    principal: Principal = Depends(resolve_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    return _view(_owned(db, principal, conversation_id))


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    principal: Principal = Depends(resolve_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    item = _owned(db, principal, conversation_id)
    item.title = payload.title
    db.commit()
    return _view(item)


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str,
    principal: Principal = Depends(resolve_principal),
    db: Session = Depends(get_db),
) -> Response:
    item = _owned(db, principal, conversation_id)
    run_ids = select(Run.id).where(Run.conversation_id == conversation_id)
    db.execute(delete(Feedback).where(Feedback.run_id.in_(run_ids)))
    db.execute(delete(RunStep).where(RunStep.run_id.in_(run_ids)))
    db.execute(delete(Run).where(Run.conversation_id == conversation_id))
    db.execute(delete(Message).where(Message.conversation_id == conversation_id))
    db.delete(item)
    db.commit()
    return Response(status_code=204)
