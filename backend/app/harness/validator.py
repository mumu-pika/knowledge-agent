from collections.abc import Callable

from app.harness.context import RunContext
from app.harness.types import Draft
from app.knowledge.retriever import Evidence


def validate_answer(
    context: RunContext, draft: Draft, evidence: list[Evidence],
    can_read: Callable[[RunContext, Evidence], bool],
) -> list[Evidence] | None:
    if not draft.text.strip() or not draft.citation_ids:
        return None
    by_id = {item.chunk_id: item for item in evidence}
    if any(chunk_id not in by_id for chunk_id in draft.citation_ids):
        return None
    cited = [by_id[chunk_id] for chunk_id in dict.fromkeys(draft.citation_ids)]
    if any(not can_read(context, item) for item in cited):
        return None
    return cited
