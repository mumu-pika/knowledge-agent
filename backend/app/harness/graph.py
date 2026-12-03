import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.harness.budget import deadline, remaining_seconds
from app.harness.context import RunContext
from app.harness.types import AnswerResult, Draft, Plan
from app.harness.validator import validate_answer
from app.knowledge.retriever import Evidence


class Planner(Protocol):
    def decide(self, question: str, history: list[dict]) -> Plan: ...


class Retriever(Protocol):
    def search(self, context: RunContext, query: str) -> list[Evidence]: ...


class Answerer(Protocol):
    def compose(self, question: str, evidence: list[Evidence], history: list[dict]) -> Draft: ...


class EvidenceAgent(Protocol):
    def collect(self, context: RunContext, question: str, history: list[dict]) -> tuple[list[Evidence], int]: ...


class QuestionState(TypedDict, total=False):
    context: RunContext
    question: str
    history: list[dict]
    plan: Plan
    query_index: int
    evidence: list[Evidence]
    search_calls: int
    draft: Draft
    result: AnswerResult
    trace: list[str]
    stage_events: list[dict]
    termination_reason: str | None


class QuestionHarness:
    def __init__(
        self, planner: Planner, retriever: Retriever, answerer: Answerer,
        can_read: Callable[[RunContext, Evidence], bool],
        evidence_agent: EvidenceAgent | None = None,
    ) -> None:
        self.planner = planner
        self.retriever = retriever
        self.answerer = answerer
        self.can_read = can_read
        self.evidence_agent = evidence_agent
        graph = StateGraph(QuestionState)
        for name, node in (("plan", self._plan), ("retrieve", self._retrieve),
                           ("agent", self._agent), ("generate", self._generate),
                           ("validate", self._validate),
                           ("finish_clarification", self._finish_clarification)):
            graph.add_node(name, self._timed(name, node))
        graph.add_edge(START, "plan")
        graph.add_conditional_edges("plan", self._after_plan, {
            "clarify": "finish_clarification", "search": "retrieve", "agent": "agent",
        })
        graph.add_edge("agent", "generate")
        graph.add_conditional_edges("retrieve", self._after_retrieve, {
            "more": "retrieve", "done": "generate",
        })
        graph.add_edge("generate", "validate")
        graph.add_edge("validate", END)
        graph.add_edge("finish_clarification", END)
        self.graph = graph.compile()

    @staticmethod
    def _timed(name: str, node: Callable[[QuestionState], dict]) -> Callable[[QuestionState], dict]:
        def wrapped(state: QuestionState) -> dict:
            started_at = datetime.now(UTC).isoformat()
            started = time.monotonic()
            output = node(state)
            events = [*state.get("stage_events", []), {
                "stage": name, "duration_ms": round((time.monotonic() - started) * 1000, 2),
                "started_at": started_at, "ended_at": datetime.now(UTC).isoformat(),
                **({"termination_reason": output["termination_reason"]}
                   if output.get("termination_reason") else {}),
            }]
            output["stage_events"] = events
            if "result" in output:
                output["result"] = replace(output["result"], stage_events=events)
            return output
        return wrapped

    def _plan(self, state: QuestionState) -> dict:
        remaining_seconds()
        plan = self.planner.decide(state["question"], state.get("history", []))
        if plan.mode not in {"simple", "compare", "clarify"}:
            plan = Plan(mode="clarify", queries=[])
        queries = [query.strip()[:300] for query in plan.queries if query.strip()][:state["context"].max_search_calls]
        if plan.mode == "clarify":
            queries = []
        if plan.mode != "clarify" and not queries:
            queries = [state["question"]]
        return {"plan": Plan(mode=plan.mode, queries=queries), "trace": ["plan"]}

    def _after_plan(self, state: QuestionState) -> str:
        if state["plan"].mode == "clarify":
            return "clarify"
        if state["plan"].mode == "compare" and self.evidence_agent is not None:
            return "agent"
        return "search"

    def _agent(self, state: QuestionState) -> dict:
        remaining_seconds()
        assert self.evidence_agent is not None
        evidence, count = self.evidence_agent.collect(state["context"], state["question"],
                                                     state.get("history", []))
        reason = getattr(self.evidence_agent, "termination_reason", None)
        return {"evidence": evidence, "search_calls": min(count, state["context"].max_search_calls),
                "termination_reason": reason,
                "trace": [*state["trace"], "agent", *([f"agent_{reason}"] if reason else [])]}

    def _retrieve(self, state: QuestionState) -> dict:
        remaining_seconds()
        context = state["context"]
        index = state.get("query_index", 0)
        count = state.get("search_calls", 0)
        evidence = list(state.get("evidence", []))
        if count < context.max_search_calls and index < len(state["plan"].queries):
            if context.deadline_monotonic is None or time.monotonic() < context.deadline_monotonic:
                evidence.extend(self.retriever.search(context, state["plan"].queries[index]))
                count += 1
        return {"evidence": evidence, "search_calls": count, "query_index": index + 1,
                "trace": [*state.get("trace", []), "retrieve"]}

    @staticmethod
    def _after_retrieve(state: QuestionState) -> str:
        if (state["query_index"] < len(state["plan"].queries)
                and state["search_calls"] < state["context"].max_search_calls):
            return "more"
        return "done"

    def _generate(self, state: QuestionState) -> dict:
        remaining_seconds()
        evidence = state.get("evidence", [])
        draft = self.answerer.compose(state["question"], evidence, state.get("history", [])) if evidence else Draft("", [])
        return {"draft": draft, "trace": [*state["trace"], "generate"]}

    def _validate(self, state: QuestionState) -> dict:
        citations = validate_answer(state["context"], state["draft"],
                                    state.get("evidence", []), self.can_read)
        result = AnswerResult(
            status="answered" if citations is not None else "insufficient_evidence",
            text=state["draft"].text if citations is not None else "当前授权资料不足，无法确认答案。",
            citations=citations or [], search_calls=state.get("search_calls", 0),
            trace=[*state["trace"], "validate"],
        )
        return {"result": result}

    @staticmethod
    def _finish_clarification(state: QuestionState) -> dict:
        return {"result": AnswerResult(
            status="clarification_needed", text="请补充要查询的制度或时间范围。",
            citations=[], search_calls=0, trace=[*state["trace"], "finish_clarification"],
        )}

    def run(self, context: RunContext, question: str, history: list[dict] | None = None) -> AnswerResult:
        token = deadline.set(context.deadline_monotonic)
        try:
            state = self.graph.invoke({"context": context, "question": question,
                                       "history": history or [], "trace": [],
                                       "stage_events": []})
            return state["result"]
        finally:
            deadline.reset(token)
