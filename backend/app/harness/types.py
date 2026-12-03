from dataclasses import dataclass, field
from typing import Literal

from app.knowledge.retriever import Evidence


@dataclass(frozen=True)
class Plan:
    mode: Literal["simple", "compare", "clarify"]
    queries: list[str]


@dataclass(frozen=True)
class Draft:
    text: str
    citation_ids: list[str]


@dataclass(frozen=True)
class AnswerResult:
    status: Literal["answered", "insufficient_evidence", "clarification_needed"]
    text: str
    citations: list[Evidence]
    search_calls: int
    trace: list[str]
    stage_events: list[dict] = field(default_factory=list)
