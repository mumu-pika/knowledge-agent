# Private deployment

## Services and data boundaries

PostgreSQL stores users, passwords, document versions, grants, chunks, conversations, run steps, and feedback. Qdrant stores vectors and opaque chunk/version IDs; it is a candidate index only. The API rechecks each candidate and each citation against current PostgreSQL grants. The single `.env.example` illustrates an online generation model and locally hosted embedding model. Using the online model sends questions and authorized document excerpts to that provider; use it only with data approved for that transfer. For a fully private deployment, replace the LLM endpoint and allowed host with enterprise controlled values. See [environment configuration](environment.md).

The Compose file binds API and web to loopback for local use. Production requires an enterprise reverse proxy with TLS, restricted ingress, and `KA_COOKIE_SECURE=true`; set `WEB_ORIGIN` and `NEXT_PUBLIC_API_URL` to the exact HTTPS origins. Do not expose Qdrant or PostgreSQL ports publicly. Protect `.env`, database volumes, and model endpoints as sensitive data.

## Startup and changes

Run from the repository root. In PowerShell, copy the environment template with:

```powershell
Copy-Item .env.example .env
```

In CMD, use:

```bat
copy .env.example .env
```

Edit `.env` with the selected model endpoints and secrets, then run these commands in either shell:

```text
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.cli index --tenant acme
docker compose ps
```

`GET /health/live` checks the API process. `GET /health/ready` checks database, Qdrant, model configuration, and HTTP reachability of both model endpoints. A model can still fail during inference; the question API returns 503 and records a failed run.

When approved document versions or ACL change, update PostgreSQL first, then run `python -m app.cli index --tenant TENANT`. Revoked access takes effect during retrieval and source reading even before index cleanup. Reindex after an embedding model or version change using a new `EMBEDDING_VERSION`; check vector dimensional compatibility before switching an existing Qdrant collection. Rebuilding a collection with a different vector dimension currently requires a new collection migration or clearing the old collection during maintenance.

Back up PostgreSQL and Qdrant volumes together at a known point in time. PostgreSQL is authoritative, so Qdrant can be rebuilt from current published versions using the index command. Restore the database, run migrations, restore or rebuild Qdrant, then check readiness and run permission smoke tests with at least two accounts.

The interactive `init` command creates one chosen user (defaults: enterprise `acme`, username `admin`), two sample documents, and their index for local verification. The separate `seed-demo` command can create an additional `bob` account for access-control experiments. Replace sample accounts and documents with enterprise identity and approved records outside local development.

## Current operational limits

The API uses synchronous question requests and one process local 45 second deadline. The deadline is checked before searches, while a model call is bounded by its client timeout; it is not a hard end-to-end cancellation. The first release has no background indexing queue, SSO, admin document entry, high availability, or token level cost accounting. Review these before a production rollout or larger MEM case study.

Question history reads up to eight recent messages, 2,400 characters, and 4,000 UTF-8 bytes; answers citing revoked sources are excluded. Conversation and message lists use pages of 50. Source opening rechecks permissions, and feedback from the same user for the same run updates the previous value. The question API accepts `request_id` for safe retries, which both clients send. Login rate limiting is process-local; multiple API workers need a shared limit at the gateway or in shared storage.
