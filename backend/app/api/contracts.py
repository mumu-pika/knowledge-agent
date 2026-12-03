"""Public response contracts shared with the frontend type generator."""

from typing import Literal

from pydantic import BaseModel


class CitationSummary(BaseModel):
    chunk_id: str
    document_id: str
    version_id: str
    title: str


class AnswerResponse(BaseModel):
    run_id: str
    status: Literal["answered", "insufficient_evidence", "clarification_needed"]
    answer: str
    citations: list[CitationSummary]


class ConversationResponse(BaseModel):
    id: str
    title: str


class MessageResponse(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    citations: list[str]
    sources: list[CitationSummary]


class SourceResponse(CitationSummary):
    content: str
    ordinal: int


class FeedbackResponse(BaseModel):
    id: str
