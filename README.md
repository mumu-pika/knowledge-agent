# Knowledge Agent

<p align="left">
  <img alt="English (current language)" src="https://img.shields.io/badge/English-0969da">
  <a href="./README.zh-CN.md"><img alt="简体中文" src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-d9d9d9"></a>
</p>

Enterprise knowledge Q&A for Web and Desktop. Answers use published documents the current user can read and include verifiable sources.

## How a question runs

[![System architecture showing FastAPI, the LangGraph request flow, and model and data dependencies.](docs/assets/system-architecture.en.png)](docs/assets/system-architecture.en.png)

## Quick start

[![Local setup from model configuration through on-demand or hot-reload startup, readiness, optional initialization, and the first answer with citations.](docs/assets/quick-start.en.png)](docs/assets/quick-start.en.png)

Run the Compose commands from the repository root in Windows PowerShell or CMD.

1. **Prepare Docker and models.** Start Docker Desktop. If `.env` is missing, run `copy .env.example .env` and configure working LLM and embedding endpoints, model IDs, and credentials. With the sample Ollama setup, start Ollama if needed and run `ollama pull bge-m3` if the model is missing. Start the model services before indexing.
2. **Choose one startup mode.**

   On demand starts PostgreSQL, Qdrant, and the API.

   ```text
   docker compose up -d --build postgres qdrant api
   ```

   Hot reload starts the backend and Web together. Leave it running and use a second terminal for subsequent commands.

   ```text
   docker compose -f compose.yaml -f compose.dev.yaml watch
   ```

3. **Check readiness and initialize if needed.** Run `curl.exe -f http://localhost:8000/health/ready`. For a new database that needs a sample account and documents, run:

   ```text
   docker compose exec api python -m app.cli init
   ```

   Enter the account details when prompted. This migrates the database, creates the sample data, and builds the index. If an account already exists, skip `init`.

4. **Open Web or Desktop.** For on-demand Web, run `docker compose up -d --build web`. With hot reload, Web is already running. Open <http://localhost:3000>.

   For Desktop development, install the Tauri prerequisites listed in the documentation below, then run:

   ```text
   cd frontend
   pnpm install --frozen-lockfile
   pnpm --filter @knowledge-agent/desktop tauri dev
   ```

5. **Verify an answer.** Sign in. With the sample data, ask about the domestic hotel reimbursement limit and open the cited source to verify the **500 CNY per night** answer.

## Documentation

- [Documentation index](docs/README.md) · [Architecture](docs/architecture/overview.md) · [Execution plan](docs/plans/execution-plan.md)
- [Configuration](docs/operations/environment.md) · [Deployment](docs/operations/deployment.md) · [Desktop distribution](docs/operations/desktop-distribution.md)
- [CI/CD and staging](docs/operations/cicd-and-staging.zh-CN.md) · [Database migrations](docs/operations/migrations.md) · [Evaluation](docs/evaluation/guide.md)
