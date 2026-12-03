"""Measure request-scoped LangGraph compilation without remote model calls."""

import json
import statistics
import time

from app.harness.graph import QuestionHarness
from app.harness.types import Draft, Plan


class Planner:
    def decide(self, question, history):
        return Plan("simple", [question])


class Retriever:
    def search(self, context, query):
        return []


class Answerer:
    def compose(self, question, evidence, history):
        return Draft("", [])


def main() -> None:
    durations = []
    for _ in range(100):
        started = time.perf_counter()
        QuestionHarness(Planner(), Retriever(), Answerer(), lambda context, evidence: True)
        durations.append((time.perf_counter() - started) * 1000)
    print(json.dumps({"samples": 100, "graph_compile_median_ms": statistics.median(durations),
                      "graph_compile_p95_ms": sorted(durations)[94]}, indent=2))


if __name__ == "__main__":
    main()
