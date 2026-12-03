from collections import defaultdict
from math import ceil


def summarize(rows: list[dict]) -> dict[str, dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["variant"]].append(row)
    output = {}
    for variant, group in grouped.items():
        size = len(group)
        cited = [r["citation_precision"] for r in group if r["citation_precision"] is not None]
        recalls = [r["expected_document_recall"] for r in group
                   if r["expected_document_recall"] is not None]
        reviewed = [r["factual_support_review"] for r in group
                    if r.get("factual_support_review") is not None]
        latencies = sorted(r["latency_ms"] for r in group)
        output[variant] = {
            "cases": size,
            "status_accuracy": sum(r["status"] == r["expected_status"] for r in group) / size,
            "status_failures": sum(r["status"] != r["expected_status"] for r in group),
            "execution_failures": sum(r["status"] == "failed" for r in group),
            "citation_authorization_rate": sum(cited) / len(cited) if cited else None,
            "empty_citation_cases": size - len(cited),
            "factual_support_rate": sum(reviewed) / len(reviewed) if reviewed else None,
            "factual_support_reviewed_cases": len(reviewed),
            "expected_document_recall": sum(recalls) / len(recalls) if recalls else None,
            "no_answer_cases": size - len(recalls),
            "p50_latency_ms": latencies[(size - 1) // 2],
            "p95_latency_ms": latencies[ceil(size * .95) - 1],
            "search_calls_mean": sum(r["search_calls"] for r in group) / size,
            "model_calls_mean": sum(r.get("model_calls", 0) for r in group) / size,
        }
    return output


def score_case(expected_docs: set[str], cited_docs: set[str], allowed_docs: set[str]) -> tuple[float | None, float | None]:
    precision = len(cited_docs & allowed_docs) / len(cited_docs) if cited_docs else None
    recall = len(cited_docs & expected_docs) / len(expected_docs) if expected_docs else None
    return precision, recall
