# Reproducible QA evaluation

The evaluation tenant is separate from the interactive `acme` demo. `seed-evaluation` migrates the schema, creates fixed `evaluation/alice` and `evaluation/bob` accounts with different grants, and indexes two fixed document versions. The command is idempotent and rejects a changed ACL or document snapshot. It uses the configured embedding endpoint; the runner uses the configured LLM. Only send this fixture, or other approved evaluation data, to an online model.

Run from the repository root in Windows CMD or PowerShell after configuring `.env`:

```text
docker compose up -d --build postgres qdrant api
docker compose exec api python -m app.cli seed-evaluation
docker compose run --rm --no-deps -v ./backend/evaluation/results:/reports api python -m app.evaluation.runner --cases evaluation/cases.example.jsonl --out /reports/report.json
```

The report appears at `backend/evaluation/results/report.json` on the host. The runner compares single-search RAG, a bounded Agent, and the model-routed Harness using the same database and model settings. It records each case's status, citations, authorization rate, expected-document recall, latency, search calls, model calls, and failure code. Report metadata includes case-file SHA-256, data snapshot SHA-256, LLM ID, embedding model and version, and policy version.

Empty citations are counted separately and have no authorization-rate value. Cases with no expected document are counted separately and do not inflate recall. `factual_support_review` is a human review field; the included smoke cases leave it `null`. Before using results in a paper, freeze a larger question set, record model releases and review criteria, obtain independent factual-support judgments, and compare repeated runs. Three smoke questions are insufficient to establish overall QA quality.

The default 45-second run budget bounds checks and model-call timeouts; a synchronous model call is not forcibly interrupted at exactly 45 seconds. Qdrant payload indexes matter on the server; the in-memory test client explicitly ignores them. After changing embedding dimensions, choose a new `QDRANT_COLLECTION`, rebuild it with the new model and `EMBEDDING_VERSION`, verify retrieval, and then switch the API. The indexer refuses to write the new dimension into the old collection.

For model-free local profiling, run these from `backend`:

```text
uv run python scripts/benchmark_retrieval.py
uv run python scripts/benchmark_graph.py
```

On the development machine on 2026-11-02, the sparse ACL fixture (100 inaccessible documents, one accessible document, 20 repetitions) produced recall `0/1` with legacy tenant-only top-four post-filtering and `1/1` with authorization pre-filtering plus PostgreSQL recheck. Median latency was 4.959 ms versus 4.563 ms; median SQL statements were 20 versus 13. These are local SQLite and in-memory Qdrant measurements, not production throughput figures. Compiling 100 request-scoped graphs had a 2.807 ms median and 5.748 ms p95. At this scale, request-scoped construction remains simpler and avoids sharing identity- or Session-bound dependencies. Agent creation and real model latency still need deployment-specific profiling before adding a cache or streaming.

## Docker integration run (2026-11-02)

The local Compose stack was started against its existing PostgreSQL and Qdrant volumes. Alembic reached `0003 (head)` at the time (the revisions were later consolidated into the `0001` baseline). The isolated evaluation fixture indexed two chunks using local Ollama `bge-m3`, and Qdrant reported both `tenant_id` and `document_id` payload indexes. The API returned `200` from `/health/ready` once Ollama was running. The evaluation report was saved to `backend/evaluation/results/report.json` (ignored by Git). The configured online LLM received only the synthetic evaluation fixture during these runs.

| Run | RAG status correct | Agent status correct | Harness status correct | Finding |
| --- | ---: | ---: | ---: | --- |
| Initial | 2/3 | 3/3 | 2/3 | RAG and Harness answered Bob's restricted finance question using his authorized but irrelevant travel document. |
| Repeat, with corrected p95 calculation | 3/3 | 3/3 | 2/3 | Harness answered the lunar travel question and cited unrelated available documents. |

All nine executions in each run completed without a transport error, and their cited documents passed the PostgreSQL authorization check. This is **not** evidence of factual support: an authorized citation may be irrelevant to the claim. `factual_support_review` remains unset for all three smoke cases. The results also vary across repeated calls despite temperature zero. Do not use these three questions or their per-route latency percentiles as a paper-level quality or performance comparison. The report's p95 uses nearest-rank calculation; with three samples it is simply the slowest call.

On a cold Ollama start, the first embedding request exceeded the gateway's 15-second embedding timeout. A direct warm-up request took about 14.8 seconds, after which rerunning the idempotent `seed-evaluation` command indexed the two chunks. Operators should start and warm the local embedding service before indexing; a production deployment should measure cold starts and choose a suitable timeout or readiness policy. The current `/health/ready` check verifies endpoint reachability but does not execute a model inference.

An API concurrency probe using four simultaneous synthetic questions exposed an `idle in transaction` connection count of four. The retriever read PostgreSQL ACLs before calling the embedding model and Qdrant, holding its read transaction across those network calls. The retriever now releases the read transaction before each remote call and still rechecks ACLs against PostgreSQL after Qdrant returns. A regression test checks both remote-call boundaries. After rebuilding the API, two simultaneous calls showed no idle transactions after the first 0.2 seconds of the probe; a separate four-call probe peaked at one idle transaction after 0.2 seconds, compared with four before the fix. All six post-fix calls returned HTTP 200, and their temporary conversations were deleted. These short local probes show the specific connection-hold improvement; they do not establish capacity or latency under sustained load.

Remaining acceptance work: freeze a larger representative question set and independent factual-support rubric, repeat runs with recorded model release IDs, test authorized yet irrelevant citations, and measure retrieval and concurrent request behavior on target-size PostgreSQL/Qdrant deployments. The existing four-point Qdrant collection cannot establish scale performance.
