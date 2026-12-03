# Knowledge Agent

Enterprise knowledge question answering for web and desktop. Employees can ask about published documents they are authorized to read, and answers include verifiable sources. **LangGraph runs the question flow; the domain Harness enforces permissions, search limits, and citation checks.**

[简体中文](README.zh-CN.md) · [Documentation](docs/README.md) · [Architecture](docs/architecture/overview.md) · [Deployment](docs/operations/deployment.md) · [Execution plan / 执行计划](docs/plans/execution-plan.md)

## Quick start

Run commands from the repository root containing `compose.yaml`, except for desktop and model service commands. They work in Windows CMD and PowerShell. **Compose starts project services, not the LLM or embedding service; embedding must be available before `init`.**

**Open Docker Desktop before starting the project with `docker compose`.** Even if Ollama is running, wait for Docker's Linux container engine to be ready. Run `docker version` and check for a `Server` section before using either startup mode.

### 0. Prepare model services

The embedding model comes from `EMBEDDING_MODEL` in `.env`; **`bge-m3` is an example, not a fixed choice**. The steps below use Ollama on the Windows host with `bge-m3` and an online generation model. Change the model name and version if you choose another model. Install Ollama first; commands work in CMD and PowerShell.

1. **Prepare configuration.** If `.env` is missing in the repository root, run the following commands. If it already exists, skip the copy to preserve its keys.

   ```text
   copy .env.example .env
   notepad .env
   ```

   For the example, check `EMBEDDING_BASE_URL=http://host.docker.internal:11434/v1`, `EMBEDDING_MODEL=bge-m3`, and `EMBEDDING_VERSION=bge-m3-v1`. For another embedding model, use the model ID exposed by your service and a new version identifier. Set working `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` values. An online LLM needs no local process; obtain its key from the provider. See the [environment guide](docs/operations/environment.md). With an existing `.env`, run only `notepad .env`.

2. **Start the embedding service.** Check whether Ollama is running on the host:

   ```text
   curl.exe http://localhost:11434/api/version
   ```

   If it cannot connect, run the following in another terminal and leave that terminal open, then retry the check:

   ```text
   ollama serve
   ```

3. **Check the embedding model.**

   ```text
   ollama list
   ```

   If your chosen model is absent, download it. For the example model, run the command below. For another model, replace `bge-m3` in the command with its Ollama name and use the same name for `EMBEDDING_MODEL` in `.env`.

   ```text
   ollama pull bge-m3
   ```

4. **Start the project.** Choose on-demand startup or backend and web hot reload below. After the API starts, check dependency access:

   ```text
   curl.exe -i http://localhost:8000/health/ready
   ```

   Readiness does not validate whether the online LLM key can complete inference; verify with an actual question.

When changing the model behind an existing index, update `EMBEDDING_VERSION` and rebuild indexes for all tenants. If vector dimensions differ, use a new `QDRANT_COLLECTION` as well. After changing `.env`, recreate the API container with `docker compose up -d --no-deps --force-recreate api` for on-demand startup or follow the [hot reload notes](#hot-reload-notes), then run the index command. See the [environment guide](docs/operations/environment.md). For an enterprise LLM or another embedding service, start that service and configure its URL, model ID, and allowed host.

```mermaid
flowchart TD
    A["0. Configure .env; start embedding; ensure LLM access"] --> B{"Choose startup mode"}
    B -->|On demand| C["1. On-demand startup (no hot reload)<br/>Start PostgreSQL, Qdrant, and the API first"]
    B -->|Hot reload| D["2. Backend and web hot reload<br/>Start both with watch"]
    C --> E{"New database and need a sample account?"}
    D --> E
    E -->|Yes, once| F["3. First-time initialization: run init"]
    E -->|No| G{"4. Choose a client"}
    F --> G
    G -->|Web: on demand| H["Start web separately"]
    G -->|Web: hot reload| I["Open the running web app"]
    G -->|Desktop| J["Run Tauri on the host"]
    C -.->|Local Navicat| K["Load development database port"]
    D -.->|Local Navicat| L["Connect to port 15432"]
```

### 1. On-demand startup (no hot reload)

```text
docker compose up -d --build postgres qdrant api
```

This starts PostgreSQL, Qdrant, and the API, without the web app. If the database already has an account and application tables, go straight to the client step; do not repeat `init`.

### 2. Backend and web hot reload

```text
docker compose -f compose.yaml -f compose.dev.yaml watch
```

**To use hot reload, start with the `watch` command above.** It starts PostgreSQL, Qdrant, the API, and the web app, then watches backend, web, and shared package sources. Keep the terminal open. It also binds PostgreSQL port `15432` to this computer for Navicat. Start Tauri separately if using the desktop client. See [hot reload notes](#hot-reload-notes).

### 3. First-time initialization for a new database only

Both startup modes share this step. **Only when no login account exists and you want local sample data**, run this once in an interactive terminal after the API starts; open a second terminal if using `watch`:

```text
docker compose exec api python -m app.cli init
```

On the first run, enter an enterprise ID (default `acme`), username (default `admin`), password (local sample default `123456`), and confirmation. `init` migrates the schema, creates the account and two sample documents, and builds the embedding index. **If an account already exists, another `init` skips and prints the credential reset command below; it does not rebuild the index.** If first-run indexing fails because the model service is unavailable, start the model service and run `docker compose exec api python -m app.cli index --tenant acme`, replacing `acme` with the enterprise ID entered during initialization; do not clear the database or recreate the account. For schema-only setup, see the [migration guide](docs/operations/migrations.md).

**To reset the enterprise ID, username, and password**, run this in an interactive terminal:

```text
docker compose exec api python -m app.cli reset-credentials
```

Enter the current enterprise ID and username, then the new enterprise ID, username, password, and confirmation. Password input is hidden and does not enter shell history. This command supports the single-account initial enterprise: it preserves documents and conversations and updates the tenant ID on vector points. It rejects a target enterprise ID already in use. Existing login tokens become invalid; log in again with the new credentials. If demo login prefilling was enabled, turn off `NEXT_PUBLIC_DEMO_LOGIN` or `VITE_DEMO_LOGIN`. The database password `POSTGRES_PASSWORD` is unchanged.

### 4. Choose a client

If you chose on-demand startup and need the web app, run the following command.

```text
docker compose up -d --build web
```

Hot reload already starts the web app, so this command is unnecessary there. Open <http://localhost:3000> and log in with an existing or initialized account. The form is empty by default. Only for the local `acme/admin/123456` sample account, set `NEXT_PUBLIC_DEMO_LOGIN=true` in `.env` and rebuild the web image to prefill it.

**Desktop:** In either mode, open another terminal on the host. Have Node.js 24, pnpm 10, Rust 1.90+, Windows C++ build tools, and WebView2 ready:

```text
cd frontend
pnpm install
pnpm --filter @knowledge-agent/desktop tauri dev
```

Skip `pnpm install` on later starts when dependencies are unchanged. The desktop client uses the same API. If you only need the desktop client, choose on-demand startup and skip the web startup command. See [desktop development and configuration](#desktop-development-and-configuration).

**Optional database access with Navicat.** Hot reload already opens the local port. For on-demand startup, run the following command to open it.

```text
docker compose -f compose.yaml -f compose.dev.yaml up -d postgres
```

Choose PostgreSQL in Navicat with host `127.0.0.1`, port `15432`, database and user `knowledge`, and the `POSTGRES_PASSWORD` from `.env`. This updates only PostgreSQL; it does not enable API or web hot reload. Keep using both Compose files on later starts if you want to retain this port.

## What it does

| Capability | Current implementation |
| --- | --- |
| Web and desktop QA | Next.js and Tauri share UI components and an API contract; login, conversations, questions, sources, and feedback |
| Bounded Agent flow | The model chooses a simple, comparison, or clarification route; a constrained LangChain Agent can run on the comparison route |
| Enterprise access control | PostgreSQL stores tenants, document versions, groups, and grants; retrieval and past sources recheck current permissions |
| Auditable answers | Qdrant supplies vector candidates; the server validates citations against retrieved, still authorized chunks and records run steps |
| Evaluation | An offline sample compares baseline RAG, a bounded Agent, and the complete Harness |

This release assumes an enterprise process has already written documents, versions, and grants to PostgreSQL. **Document intake, upload, parsing, approval, and an administration UI are not implemented yet.**

## How a question runs

```text
Next.js web ─────┐
                 ├─ FastAPI: auth, conversations, QA, runs ─ PostgreSQL: documents, versions, ACL
Tauri desktop ───┘                 │
                                  └─ LangGraph domain Harness
                                     plan → authorized search → generate → validate citations
                                               │                   │
                                               └─ Qdrant + private embedding model
                                                       general LLM (private or approved online)
```

The model proposes search terms and a route. The server controls identity, document permissions, search budgets, and final citation validation. Qdrant holds a search index; PostgreSQL remains authoritative for document versions and grants. See the [architecture guide](docs/architecture/overview.md).

## Stack

| Layer | Technology |
| --- | --- |
| Web / desktop | Next.js, React, TypeScript / Tauri 2 |
| API and orchestration | Python, FastAPI, LangGraph, LangChain |
| Data and retrieval | PostgreSQL, SQLAlchemy, Qdrant, a separate embedding service |
| Models | Separately configured OpenAI compatible general LLM and embedding model |

## Startup configuration and troubleshooting

Before the first launch, check the database password, session secret, and the URLs, model IDs, and credentials for both model services in `.env`. The sample `LLM_API_KEY` cannot make real requests. See the [environment guide](docs/operations/environment.md) for each field and for reaching a host model from Docker.

| Check | Action |
| --- | --- |
| Docker cannot find `//./pipe/dockerDesktopLinuxEngine` | Start Docker Desktop, wait for `docker version` to show a `Server` section, then retry the Compose command |
| Container status | Run `docker compose ps` from the repository root |
| API and dependencies | Run `curl.exe -i http://localhost:8000/health/ready` |
| Login failure | Use an existing account; for a new database, run `init` in [step 3](#3-first-time-initialization-for-a-new-database-only) |
| Question returns `503` | Run `docker compose logs -f api`; check model services, URLs, model IDs, and keys |

`/health/ready` checks reachability, not whether model inference works. After login, ask about the domestic hotel reimbursement limit and check the citation; the sample answer is **500 CNY per night**. See [deployment](docs/operations/deployment.md) for the data boundary when using an online LLM.

## Hot reload notes

`watch` in step ② syncs backend and web source and retains the PostgreSQL and Qdrant volumes. Configuration changes require recreating the relevant container:

| Change | Run from the repository root |
| --- | --- |
| API `.env` values | `docker compose -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate api` |
| Web `NEXT_PUBLIC_*` values | `docker compose -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate web` |

View development logs with `docker compose -f compose.yaml -f compose.dev.yaml logs -f api web`. Stop containers with `docker compose down`; `down -v` deletes data volumes.

## Desktop development and configuration

Start Tauri as shown in step ④ and keep its terminal open; press `Ctrl+C` to stop it. The desktop client defaults to `http://localhost:8000`. For another API, set `VITE_API_URL` and the allowed Tauri capability address; see [desktop distribution](docs/operations/desktop-distribution.md).

Login fields are empty by default. For the local `acme/admin/123456` account, set `VITE_DEMO_LOGIN=true` in `frontend/apps/desktop/.env.local` to prefill them. This only changes the form, not the account.

## Maintenance and checks

- After adding a migration, run `docker compose exec api alembic upgrade head`; see [migration history](docs/operations/migrations.md). After changing documents or indexes, run `docker compose exec api python -m app.cli index --tenant acme`, replacing `acme` with the actual tenant ID. For vector dimension changes, see [deployment](docs/operations/deployment.md).
- In `backend`, run `uv sync`, `uv run pytest -q`, `uv run ruff check .`, and `uv run python scripts/generate_frontend_contracts.py --check`. In `frontend`, run `pnpm test` and `pnpm build`. See [evaluation](docs/evaluation/guide.md) for the report command and [deployment](docs/operations/deployment.md) for operational limits.

## Scope and next steps

The domain Harness is focused on access controlled QA. It does not currently provide a general Agent workbench, dynamic MCP tool management, or long term conversation summaries. A future administration module can add intake, parsing, review, publication, and reindexing around the existing document and grant tables. See the [AgentForge comparison (Chinese)](docs/architecture/agentforge-comparison.md) for concrete ideas.
