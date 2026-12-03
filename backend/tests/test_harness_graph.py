from dataclasses import dataclass

from app.harness.context import RunContext
from app.harness.graph import QuestionHarness
from app.harness.types import Draft, Plan
from app.knowledge.retriever import Evidence


@dataclass
class FakePlanner:
    plan: Plan

    def decide(self, question: str, history=()) -> Plan:
        return self.plan


class FakeRetriever:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, context: RunContext, query: str) -> list[Evidence]:
        self.queries.append(query)
        return [Evidence(
            chunk_id=f"chunk-{len(self.queries)}", document_id="policy", version_id="v1",
            title="差旅制度", content=f"{query}的标准", score=0.9,
        )]


@dataclass
class FakeAnswerer:
    citation_ids: list[str]

    def compose(self, question: str, evidence: list[Evidence], history=()) -> Draft:
        return Draft(text="根据制度，标准已调整。", citation_ids=self.citation_ids)


def context(max_calls: int = 2) -> RunContext:
    return RunContext(run_id="run-1", user_id="alice", tenant_id="acme",
                      conversation_id="chat-1", max_search_calls=max_calls)


def test_model_selected_comparison_runs_two_authorized_searches() -> None:
    retriever = FakeRetriever()
    harness = QuestionHarness(
        planner=FakePlanner(Plan(mode="compare", queries=["2025住宿", "2026住宿"])),
        retriever=retriever,
        answerer=FakeAnswerer(["chunk-1", "chunk-2"]),
        can_read=lambda ctx, item: True,
    )
    result = harness.run(context(), "今年和去年住宿标准有什么变化？")
    assert result.status == "answered"
    assert retriever.queries == ["2025住宿", "2026住宿"]
    assert [item.chunk_id for item in result.citations] == ["chunk-1", "chunk-2"]
    assert result.search_calls == 2


def test_model_cannot_use_unretrieved_citation_or_exceed_budget() -> None:
    retriever = FakeRetriever()
    harness = QuestionHarness(
        planner=FakePlanner(Plan(mode="compare", queries=["a", "b", "c"])),
        retriever=retriever,
        answerer=FakeAnswerer(["made-up"]),
        can_read=lambda ctx, item: True,
    )
    result = harness.run(context(max_calls=2), "比较三个版本")
    assert result.status == "insufficient_evidence"
    assert retriever.queries == ["a", "b"]
    assert result.citations == []


def test_revoked_evidence_is_not_returned_even_after_generation() -> None:
    harness = QuestionHarness(
        planner=FakePlanner(Plan(mode="simple", queries=["住宿"])),
        retriever=FakeRetriever(),
        answerer=FakeAnswerer(["chunk-1"]),
        can_read=lambda ctx, item: False,
    )
    result = harness.run(context(), "住宿上限？")
    assert result.status == "insufficient_evidence"
    assert result.citations == []


def test_complex_route_can_delegate_search_to_bounded_agent() -> None:
    class Agent:
        def collect(self, ctx: RunContext, question: str, history=()) -> tuple[list[Evidence], int]:
            assert ctx.user_id == "alice"
            return [Evidence("agent-chunk", "policy", "v1", "制度", "上限500元", 0.9)], 1

    harness = QuestionHarness(
        planner=FakePlanner(Plan(mode="compare", queries=["今年", "去年"])),
        retriever=FakeRetriever(), answerer=FakeAnswerer(["agent-chunk"]),
        can_read=lambda ctx, item: True, evidence_agent=Agent(),
    )
    result = harness.run(context(), "比较制度")
    assert result.status == "answered"
    assert result.search_calls == 1
    assert "agent" in result.trace


def test_clarify_mode_with_search_queries_still_asks_for_context() -> None:
    retriever = FakeRetriever()
    harness = QuestionHarness(
        planner=FakePlanner(Plan(mode="clarify", queries=["hotel reimbursement limit"])),
        retriever=retriever,
        answerer=FakeAnswerer(["chunk-1"]),
        can_read=lambda ctx, item: True,
    )
    result = harness.run(context(), "What is the hotel reimbursement limit?")
    assert result.status == "clarification_needed"
    assert retriever.queries == []
    assert result.search_calls == 0


def test_safe_history_reaches_planner_and_answerer() -> None:
    class HistoryPlanner:
        def decide(self, question, history):
            assert history == [{"role": "user", "content": "去年住宿标准？"}]
            return Plan(mode="simple", queries=["去年住宿标准"])

    class HistoryAnswerer:
        def compose(self, question, evidence, history):
            assert history[0]["content"] == "去年住宿标准？"
            return Draft(text="标准已调整。", citation_ids=["chunk-1"])

    result = QuestionHarness(HistoryPlanner(), FakeRetriever(), HistoryAnswerer(),
                             lambda ctx, item: True).run(
        context(), "那今年呢？", [{"role": "user", "content": "去年住宿标准？"}])
    assert result.status == "answered"


def test_run_deadline_reaches_model_nodes() -> None:
    import time

    from app.harness.budget import remaining_seconds

    class BudgetPlanner:
        def decide(self, question, history):
            assert remaining_seconds() is not None
            return Plan("clarify", [])

    limited = RunContext(run_id="deadline", user_id="alice", tenant_id="acme",
                         conversation_id="chat", deadline_monotonic=time.monotonic() + 2)
    result = QuestionHarness(BudgetPlanner(), FakeRetriever(), FakeAnswerer([]),
                             lambda ctx, item: True).run(limited, "需要什么？")
    assert result.status == "clarification_needed"
    assert result.stage_events[0]["stage"] == "plan"
    assert "duration_ms" in result.stage_events[0]


def test_clarify_mode_without_search_queries_asks_for_context() -> None:
    retriever = FakeRetriever()
    harness = QuestionHarness(
        planner=FakePlanner(Plan(mode="clarify", queries=[])),
        retriever=retriever,
        answerer=FakeAnswerer([]),
        can_read=lambda ctx, item: True,
    )
    result = harness.run(context(), "What model are you?")
    assert result.status == "clarification_needed"
    assert retriever.queries == []
