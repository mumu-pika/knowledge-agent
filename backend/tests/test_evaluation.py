from app.evaluation.metrics import score_case, summarize


def test_fixed_fixture_is_idempotent_and_preserves_acl() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.db.models import Base
    from app.evaluation.fixture import seed_fixture
    from app.knowledge.repository import list_readable_documents

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_fixture(db)
        seed_fixture(db)
        alice = {d.id for d in list_readable_documents(db, "eval-alice", "evaluation")}
        bob = {d.id for d in list_readable_documents(db, "eval-bob", "evaluation")}
    assert alice == {"eval-travel", "eval-finance"}
    assert bob == {"eval-travel"}


def test_case_scores_block_unexpected_citations():
    assert score_case({"allowed"}, {"allowed", "private"}, {"allowed"}) == (0.5, 1.0)


def test_summary_groups_variants():
    rows = [{"variant": "rag", "status": "answered", "expected_status": "answered",
             "citation_precision": 1, "expected_document_recall": 1, "latency_ms": 10,
             "search_calls": 1}]
    assert summarize(rows)["rag"]["status_accuracy"] == 1


def test_empty_citations_are_reported_separately_from_authorization() -> None:
    rows = [{"variant": "rag", "status": "insufficient_evidence",
             "expected_status": "answered", "citation_precision": None,
             "expected_document_recall": 0, "latency_ms": 10,
             "search_calls": 0, "model_calls": 1}]
    summary = summarize(rows)["rag"]
    assert summary["empty_citation_cases"] == 1
    assert summary["citation_authorization_rate"] is None
    assert summary["status_failures"] == 1


def test_no_answer_cases_do_not_inflate_expected_document_recall() -> None:
    precision, recall = score_case(set(), set(), {"allowed"})
    assert precision is None
    assert recall is None
    summary = summarize([{"variant": "rag", "status": "insufficient_evidence",
                          "expected_status": "insufficient_evidence", "citation_precision": precision,
                          "expected_document_recall": recall, "latency_ms": 1,
                          "search_calls": 1, "model_calls": 1}])["rag"]
    assert summary["no_answer_cases"] == 1
    assert summary["expected_document_recall"] is None


def test_p95_latency_includes_slowest_of_three_cases() -> None:
    rows = [{"variant": "rag", "status": "answered", "expected_status": "answered",
             "citation_precision": None, "expected_document_recall": None,
             "latency_ms": latency, "search_calls": 0, "model_calls": 0}
            for latency in (100, 200, 1000)]
    summary = summarize(rows)["rag"]
    assert summary["p50_latency_ms"] == 200
    assert summary["p95_latency_ms"] == 1000
