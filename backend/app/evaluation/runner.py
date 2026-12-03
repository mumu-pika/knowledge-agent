"""Run repeatable offline comparisons against the same private model and data snapshot."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from qdrant_client import QdrantClient
from sqlalchemy import select

from app.api.qa import DatabaseRetriever
from app.db.models import User
from app.db.session import session_factory
from app.evaluation.fixture import SNAPSHOT, snapshot_digest
from app.evaluation.metrics import score_case, summarize
from app.harness.agent import LangChainEvidenceAgent
from app.harness.context import RunContext
from app.harness.graph import QuestionHarness
from app.harness.types import Plan
from app.knowledge.repository import can_read_version, list_readable_documents
from app.models.gateway import LocalModelGateway


class FixedPlanner:
    def __init__(self, mode: str):
        self.mode = mode

    def decide(self, question: str, history: list[dict]) -> Plan:
        return Plan(mode=self.mode, queries=[question])


class ModelCallCounter(BaseCallbackHandler):
    def __init__(self) -> None:
        self.calls = 0

    def on_llm_start(self, *args, **kwargs) -> None:
        self.calls += 1

    def on_chat_model_start(self, *args, **kwargs) -> None:
        self.calls += 1


def run(cases_path: Path, output_path: Path) -> dict:
    case_bytes = cases_path.read_bytes()
    cases = [json.loads(line) for line in case_bytes.decode("utf-8").splitlines() if line.strip()]
    model = LocalModelGateway.from_env()
    qdrant = QdrantClient(url=os.environ["QDRANT_URL"])
    rows = []
    with session_factory()() as db:
        data_digest = snapshot_digest(db)
        retriever = DatabaseRetriever(db, qdrant, model)
        for case in cases:
            user = db.scalar(select(User).where(User.tenant_id == case["tenant_id"],
                                                User.username == case["username"]))
            if user is None:
                raise ValueError(f"evaluation user missing: {case['username']}")
            allowed = {doc.id for doc in list_readable_documents(db, user.id, user.tenant_id)}
            for variant in ("rag", "agent", "harness"):
                counter = ModelCallCounter()
                model.callback_handler = counter
                planner = model if variant == "harness" else FixedPlanner("compare" if variant == "agent" else "simple")
                harness = QuestionHarness(
                    planner=planner, retriever=retriever, answerer=model,
                    can_read=lambda ctx, evidence: can_read_version(db, ctx.user_id, ctx.tenant_id, evidence.version_id),
                    evidence_agent=LangChainEvidenceAgent(model.chat, retriever, counter) if variant != "rag" else None,
                )
                context = RunContext(run_id=str(uuid4()), user_id=user.id, tenant_id=user.tenant_id,
                                     conversation_id="offline", max_search_calls=2,
                                     deadline_monotonic=time.monotonic() + 45)
                started = time.monotonic()
                try:
                    result = harness.run(context, case["question"])
                    status = result.status
                    cited = {item.document_id for item in result.citations}
                    search_calls = result.search_calls
                    trace = result.trace
                    error_code = None
                except Exception as error:
                    status = "failed"
                    cited = set()
                    search_calls = 0
                    trace = []
                    error_code = type(error).__name__
                elapsed = (time.monotonic() - started) * 1000
                precision, recall = score_case(set(case.get("expected_document_ids", [])), cited, allowed)
                rows.append({"case_id": case["id"], "variant": variant, "status": status,
                             "expected_status": case["expected_status"], "cited_document_ids": sorted(cited),
                             "citation_precision": precision, "expected_document_recall": recall,
                             "factual_support_review": case.get("factual_support"),
                             "model_calls": counter.calls,
                             "latency_ms": round(elapsed, 2), "search_calls": search_calls,
                             "trace": trace, "error_code": error_code})
    report = {"metadata": {"llm_model": os.environ["LLM_MODEL"],
                           "embedding_model": os.environ["EMBEDDING_MODEL"],
                           "embedding_version": os.environ["EMBEDDING_VERSION"],
                           "policy_version": "v1", "case_set_version": "v1",
                           "case_set_sha256": hashlib.sha256(case_bytes).hexdigest(),
                           "data_snapshot": SNAPSHOT,
                           "data_snapshot_sha256": data_digest,
                           "cases": str(cases_path)},
              "summary": summarize(rows), "rows": rows}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.cases, args.out)["summary"], indent=2))
