# Knowledge Agent

面向企业私有知识的智能问答系统。员工在网页端或桌面端登录后，只能检索自己有权阅读的已发布文档；答案附带可核查的来源。**LangGraph 负责问答流程，领域 Harness 负责权限、检索预算和引用校验。**

[English](README.md) · [文档目录](docs/README.md) · [架构说明](docs/architecture/overview.md) · [部署说明](docs/operations/deployment.md) · [执行计划](docs/plans/execution-plan.md)

## 快速启动

除桌面端和模型服务命令外，以下命令都在包含 `compose.yaml` 的项目根目录执行，适用于 Windows CMD 和 PowerShell。**Compose 只启动项目服务，不启动 LLM 或 Embedding 模型服务；运行 `init` 前也需要 Embedding 服务可用。**

**执行任何 `docker compose` 启动命令前，先打开 Docker Desktop。** 启动 Ollama 后，仍需等待 Docker 的 Linux 容器引擎就绪。运行 `docker version`，确认输出包含 `Server` 信息后，再按下方任一方式启动。

### 0. 准备模型服务

向量模型由 `.env` 的 `EMBEDDING_MODEL` 指定，**不固定为 `bge-m3`**。以下以“Windows 宿主机 Ollama 提供 `bge-m3` + 线上生成模型”为可运行示例；选择其他模型时同步修改模型名与版本。需要先安装 Ollama；命令适用于 CMD 和 PowerShell。

1. **准备配置。** 项目根目录没有 `.env` 时执行以下命令；已有文件则跳过复制，以免覆盖密钥。

   ```text
   copy .env.example .env
   notepad .env
   ```

   使用示例时确认 `EMBEDDING_BASE_URL=http://host.docker.internal:11434/v1`、`EMBEDDING_MODEL=bge-m3` 和 `EMBEDDING_VERSION=bge-m3-v1`；选择其他向量模型时，改为服务实际提供的模型 ID 和新的版本标识。填入可用的 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`。线上 LLM 无需本机进程，密钥从服务商获取；详见[环境变量说明](docs/operations/environment.md)。已有 `.env` 时只运行 `notepad .env`。

2. **启动向量服务。** 先检查 Ollama 是否已在本机运行：

   ```text
   curl.exe http://localhost:11434/api/version
   ```

   若无法连接，在另一个终端执行并保持该终端开启，然后重试上面的检查命令：

   ```text
   ollama serve
   ```

3. **检查向量模型。**

   ```text
   ollama list
   ```

   列表中没有所选模型时先下载它；例如示例模型使用下面的命令。若选择其他模型，将命令中的 `bge-m3` 换为 Ollama 提供的目标模型名称，并让 `.env` 的 `EMBEDDING_MODEL` 与下载后的名称相同。

   ```text
   ollama pull bge-m3
   ```

4. **继续启动项目。** 按下图选择按需启动或后端与网页端热更新。API 启动后检查依赖连接：

   ```text
   curl.exe -i http://localhost:8000/health/ready
   ```

   就绪检查不验证线上 LLM 密钥能否完成推理，最终还需实际提问。

已有索引改用另一向量模型时，更新 `EMBEDDING_VERSION` 并重建所有租户的索引；若向量维度不同，还需使用新的 `QDRANT_COLLECTION`。修改 `.env` 后，按需启动时运行 `docker compose up -d --no-deps --force-recreate api`，热更新时按[热更新补充](#热更新补充)重建 API 容器，再运行索引命令；详见[环境变量说明](docs/operations/environment.md)。若改用企业私有 LLM 或其他向量服务，也需启动相应服务并配置地址、模型 ID 与允许的主机。

```mermaid
flowchart TD
    A["0. 配置 .env；启动 Embedding；确保 LLM 可用"] --> B{"选择启动方式"}
    B -->|按需启动| C["① 按需启动（无热更新）<br/>先启动 PostgreSQL、Qdrant 和 API"]
    B -->|热更新| D["② 后端与网页端热更新<br/>用 watch 一起启动"]
    C --> E{"新库且需要示例账号？"}
    D --> E
    E -->|是，仅一次| F["③ 首次初始化：运行 init"]
    E -->|否| G{"④ 选择客户端"}
    F --> G
    G -->|网页端：按需启动| H["另行启动 web"]
    G -->|网页端：热更新| I["直接打开网页"]
    G -->|桌面端| J["本机运行 Tauri"]
    C -.->|本机 Navicat| K["加载开发配置的数据库端口"]
    D -.->|本机 Navicat| L["直接连接 15432"]
```

### ① 按需启动（无热更新）

```text
docker compose up -d --build postgres qdrant api
```

此模式启动 PostgreSQL、Qdrant 和 API，不启动网页端。已有账号和业务表时，直接进入客户端步骤；无需重复执行 `init`。

### ② 后端与网页端热更新

```text
docker compose -f compose.yaml -f compose.dev.yaml watch
```

**选这条路径时，从上面的 `watch` 命令开始。** 它会启动 PostgreSQL、Qdrant、API 和网页端，并监听后端、网页端及共用包的源码；保持终端运行。它也会把 PostgreSQL 的 `15432` 端口绑定到本机，供 Navicat 使用。桌面端仍需另开终端启动 Tauri。更多说明见[热更新补充](#热更新补充)。

### ③ 仅全新数据库首次初始化

两种启动方式共用此步骤。**只有尚未创建登录账号、且需要本地示例数据时**，在 API 启动后于交互式终端执行一次；使用 `watch` 时请另开终端：

```text
docker compose exec api python -m app.cli init
```

首次运行时，按提示输入企业标识（默认 `acme`）、用户名（默认 `admin`）、密码（本地示例默认 `123456`）和确认密码。`init` 会执行迁移、创建该账号及两份示例文档，并调用 Embedding 服务建立索引。**已有账号时再次执行 `init` 会直接跳过，并提示下方的登录信息重置命令；不会重复索引。**如果首次运行在索引阶段因模型服务不可用而失败，启动模型服务后执行 `docker compose exec api python -m app.cli index --tenant acme`，将 `acme` 换成初始化时输入的企业标识，无需清库或重建账号。仅需数据库结构时，参见[迁移说明](docs/operations/migrations.md)。

**需要重置企业标识、用户名和密码**时，在交互式终端执行：

```text
docker compose exec api python -m app.cli reset-credentials
```

依次输入**原企业标识、原用户名、新企业标识、新用户名、新密码及确认密码**；密码输入不会显示在终端，也不会进入命令历史。该命令适用于只有一个账号的初始企业，会保留文档和会话，并同步变更向量索引的租户标识；目标企业标识已被占用时会拒绝执行。旧登录令牌会失效，网页端和桌面端需用新信息登录。如果曾开启示例账号预填，请关闭 `NEXT_PUBLIC_DEMO_LOGIN` 或 `VITE_DEMO_LOGIN`。数据库密码 `POSTGRES_PASSWORD` 不受影响。

### ④ 选择客户端

选择按需启动后，如需访问网页端，再运行以下命令。

```text
docker compose up -d --build web
```

热更新模式已启动网页端，无需此命令。打开 <http://localhost:3000>，使用现有或初始化时设置的账号登录。登录框默认不预填；仅使用 `acme/admin/123456` 本地示例账号时，可将 `.env` 的 `NEXT_PUBLIC_DEMO_LOGIN` 设为 `true` 并重新构建网页镜像。

**桌面端：**两种模式都在本机另开终端运行；准备 Node.js 24、pnpm 10、Rust 1.90+、Windows C++ 构建工具和 WebView2：

```text
cd frontend
pnpm install
pnpm --filter @knowledge-agent/desktop tauri dev
```

依赖未变化时，后续启动可跳过 `pnpm install`。桌面端连接同一个 API。只用桌面端时，可以选择按需启动并跳过网页端启动命令。配置说明见[桌面端开发与配置](#桌面端开发与配置)。

**可选：用 Navicat 查看数据库。** 热更新已开放本机端口。选择按需启动时，运行以下命令开放端口。

```text
docker compose -f compose.yaml -f compose.dev.yaml up -d postgres
```

Navicat 选择 PostgreSQL，填写主机 `127.0.0.1`、端口 `15432`、数据库和用户名 `knowledge`，密码取自 `.env` 的 `POSTGRES_PASSWORD`。这条命令只更新 PostgreSQL，不会开启 API 或网页端热更新；以后需要保留此端口，启动 Compose 时也要加载两份配置文件。

## 能做什么

| 能力 | 当前实现 |
| --- | --- |
| 双端问答 | Next.js 网页端与 Tauri 桌面端共用 API 和界面组件；支持登录、会话、提问、来源查看与反馈 |
| 受控 Agent | 模型选择普通检索、比较检索或澄清路径；比较路径可调用受限的 LangChain Agent；服务端限制步骤和检索次数 |
| 企业知识权限 | PostgreSQL 保存租户、文档版本、分组授权；检索和历史来源读取都复核当前权限 |
| 可追溯回答 | Qdrant 提供向量候选，服务端验证引用确实来自本次检索且仍可访问；运行状态和步骤写入数据库 |
| 评测入口 | 提供离线评测样例，用于比较基础 RAG、受限 Agent 与完整 Harness |

当前版本假设文档、版本和授权记录已由企业流程写入 PostgreSQL。**文档录入、上传、解析和审批后台尚未实现。**

## 问答如何运行

```text
Next.js 网页端 ─┐
               ├─ FastAPI：认证、会话、问答、运行记录 ─ PostgreSQL：文档、版本、权限
Tauri 桌面端 ──┘                 │
                               └─ LangGraph 领域 Harness
                                  规划 → 授权检索 → 生成 → 引用校验
                                    │         │          │
                                    │         └─ Qdrant 向量索引 + 私有 Embedding
                                    └─ 通用 LLM（私有或获准的线上服务）
```

模型可以提出检索词并选择问答路径；用户身份、文档权限、检索预算和最终引用校验由服务端控制。Qdrant 只保存检索索引，PostgreSQL 是文档版本与授权的权威数据源。详见[架构说明](docs/architecture/overview.md)。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 网页端 / 桌面端 | Next.js、React、TypeScript / Tauri 2 |
| API 与编排 | Python、FastAPI、LangGraph、LangChain |
| 数据与检索 | PostgreSQL、SQLAlchemy、Qdrant；独立的 Embedding 服务 |
| 模型 | 兼容 OpenAI 接口的通用 LLM 与 Embedding 模型，分别配置 |

## 启动配置与排障

首次启动前，在 `.env` 中确认数据库密码、会话密钥，以及生成模型和向量模型的地址、模型 ID 与凭据。示例 `LLM_API_KEY` 不能用于实际请求；字段含义和 Docker 访问宿主机模型的方法见[环境变量说明](docs/operations/environment.md)。

| 检查项 | 操作 |
| --- | --- |
| 提示找不到 `//./pipe/dockerDesktopLinuxEngine` | 启动 Docker Desktop，等 `docker version` 显示 `Server` 信息，再重试原来的 Compose 命令 |
| 容器状态 | 在项目根目录执行 `docker compose ps` |
| API 与依赖 | 执行 `curl.exe -i http://localhost:8000/health/ready` |
| 登录失败 | 确认使用已有账号；全新库按[步骤 ③](#③-仅全新数据库首次初始化)运行 `init` |
| 问答返回 `503` | 执行 `docker compose logs -f api`，检查模型服务、地址、模型 ID 和密钥 |

`/health/ready` 只检查依赖可达，不能证明模型能完成推理。登录后可用示例文档提问“国内酒店每晚报销上限是多少？”，检查答案及引用；示例值为 **500 元/晚**。线上模型的数据传输边界见[部署说明](docs/operations/deployment.md)。

## 热更新补充

步骤 ② 的 `watch` 会同步后端和网页端源码，并保留 PostgreSQL 和 Qdrant 数据卷。配置变化需重新创建对应容器：

| 变更 | 在项目根目录执行 |
| --- | --- |
| API 的 `.env` | `docker compose -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate api` |
| 网页端的 `NEXT_PUBLIC_*` | `docker compose -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate web` |

查看开发日志：`docker compose -f compose.yaml -f compose.dev.yaml logs -f api web`。停止容器用 `docker compose down`；`down -v` 会删除数据卷。

## 桌面端开发与配置

按[步骤 ④](#④-选择客户端)启动 Tauri，并保持终端运行；按 `Ctrl+C` 停止。桌面端默认连接 `http://localhost:8000`。切换 API 时需同时设置 `VITE_API_URL` 和 Tauri capability 允许地址，详见[桌面端分发说明](docs/operations/desktop-distribution.md)。

登录框默认不预填。本地使用 `acme/admin/123456` 时，可在 `frontend/apps/desktop/.env.local` 中设置 `VITE_DEMO_LOGIN=true`；这只预填输入框，不会创建账号。

## 维护与验证

- 新增迁移后执行 `docker compose exec api alembic upgrade head`，详见[迁移历史](docs/operations/migrations.md)。文档或索引变更后执行 `docker compose exec api python -m app.cli index --tenant acme`，并替换实际租户 ID。向量维度变化见[部署说明](docs/operations/deployment.md)。
- 在 `backend` 中执行 `uv sync`、`uv run pytest -q`、`uv run ruff check .`、`uv run python scripts/generate_frontend_contracts.py --check`；在 `frontend` 中执行 `pnpm test`、`pnpm build`。评测命令见[评测说明](docs/evaluation/guide.md)，运行限制见[部署说明](docs/operations/deployment.md)。

## 当前边界与下一步

已有的领域 Harness 聚焦受权限约束的问答，并不提供通用 Agent 工作台、动态 MCP 工具管理或长期对话摘要。计划中的管理后台可围绕现有文档版本与授权表增加录入、解析、审核、发布和重建索引。与 AgentForge 的对比及可借鉴方向见[项目对比分析](docs/architecture/agentforge-comparison.md)。
