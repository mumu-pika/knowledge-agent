# `.env` 配置参考

仓库只保留一份 `.env.example`，展示“线上生成模型 + 本地向量模型”。在仓库根目录复制为 `.env`，然后编辑文件：

| PowerShell | CMD |
| --- | --- |
| `Copy-Item .env.example .env` | `copy .env.example .env` |

`.env` 已在 `.gitignore` 中。`.env.example` 给出完整的本地演示值：数据库密码 `123456` 和登录签名密钥都是公开示例，不能用于正式环境；`LLM_API_KEY` 的 48 个 `x` 仅按前一版示例的长度做掩码，必须换成服务商发放的完整真实 Key。服务商官方文档没有公布固定的 Key 长度，不应按掩码校验实际 Key。不要把真实 API Key 写进示例文件、前端的 `NEXT_PUBLIC_*` 变量，或贴到问题报告里。

## 密钥如何填写

| 变量 | 来源与要求 |
| --- | --- |
| `POSTGRES_PASSWORD` | 自己生成的数据库密码。项目把它用于数据库初始化及 API 连接。建议使用字母、数字、`-`、`_` 等 URL 安全字符，因为当前 Compose 会把密码插入数据库连接 URL。 |
| `KNOWLEDGE_AGENT_SESSION_SECRET` | 自己生成、至少 32 字符的随机字符串，用于签发登录令牌。改动后现有登录令牌会失效。 |
| `LLM_API_KEY` | 在线模型服务商控制台创建的 API Key。示例值没有调用权限；私有模型若无需认证，可以使用服务约定的占位值。 |
| `EMBEDDING_API_KEY` | 向量模型服务的 Key；本地无认证的兼容服务可用 `local-only`。 |

`POSTGRES_PASSWORD` 对应 PostgreSQL 的 `knowledge` 数据库账号，**不是**网页登录密码。`compose.yaml` 会把它同时传给 PostgreSQL 容器，并拼入 API 容器的 `DATABASE_URL`；`backend/migrations/env.py` 运行时读取该 URL，覆盖 `backend/alembic.ini` 中留空的 `sqlalchemy.url`。首次执行 `python -m app.cli init` 时输入的企业标识（默认 `acme`）、用户名（默认 `admin`）和密码（本地示例默认 `123456`）是**应用用户凭据**，密码经哈希后存入 `users` 表，不会替换数据库密码。重置这三项登录信息用 `docker compose exec api python -m app.cli reset-credentials`，按提示输入原值和新值；不要通过修改 `POSTGRES_PASSWORD` 来改网页登录密码。

如果本机有 Python，以下命令在 PowerShell 和 CMD 都可执行。分别运行两次，为数据库密码和会话密钥生成**不同**的值，并复制到 `.env`：

```text
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

不要把 `.env` 提交到 Git。修改 `.env.example` 不会自动改已有的 `.env`；若数据库已经使用持久化数据卷初始化，事后只改 `POSTGRES_PASSWORD` 也不会自动改数据库中该用户的密码，应按数据库密码轮换流程同步修改。执行 `docker compose config` 会展示解析后的配置，分享其输出前先清除凭据。

## 模型地址与名称

`LLM_BASE_URL` 和 `EMBEDDING_BASE_URL` 是**基础地址**，由 SDK 在其后调用聊天或向量接口；不要填具体的 `/chat/completions` 或 `/embeddings` 终点。`LLM_MODEL` 和 `EMBEDDING_MODEL` 填服务实际暴露的模型 ID，不能只填任意展示名称。两类模型分别配置，生成模型可以在线，向量模型可以留在本地或企业内网。

`.env.example` 使用 DeepSeek 作为线上生成示例。其[官方 API 入门文档](https://api-docs.deepseek.com/guides/search_fetch)列出的 OpenAI 兼容基础地址是 `https://api.deepseek.com`，当前示例模型 ID 为 `deepseek-flash`。在[平台](https://platform.deepseek.com/)创建自己的 Key，再填入 `.env`：

```dotenv
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
LLM_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
ALLOWED_MODEL_HOSTS=api.deepseek.com,host.docker.internal
```

示例 Key 只展示填写位置，不能用于真实请求。把它换成服务商实际发放的 Key。换其他 OpenAI 兼容服务或企业私有 LLM 时，按服务文档更换三项 `LLM_*` 配置，并把其 URL **主机名**加入 `ALLOWED_MODEL_HOSTS`。只使用 HTTPS 访问公网模型；`ALLOW_INTERNAL_MODEL_HTTP=true` 仅用于本机或可信内网中的 HTTP 向量服务。

`.env.example` 仅以 Windows 宿主机上的 Ollama 和 `bge-m3` 为示例，端口为 `11434`。实际向量模型由 `EMBEDDING_MODEL` 配置，可选择服务提供的其他模型。Docker Desktop 内的 API 容器通过 `host.docker.internal` 访问宿主机；容器内的 `localhost` 指向 API 容器自身。先启动向量服务并安装所选模型，再填写：

```dotenv
EMBEDDING_BASE_URL=http://host.docker.internal:11434/v1
EMBEDDING_MODEL=bge-m3
EMBEDDING_API_KEY=local-only
EMBEDDING_VERSION=bge-m3-v1
ALLOW_INTERNAL_MODEL_HTTP=true
```

`bge-m3` 只是模型 ID 示例；`EMBEDDING_MODEL` 必须与服务实际暴露的 ID 一致。`EMBEDDING_VERSION` 标识索引使用的向量模型版本，`QDRANT_COLLECTION` 选择向量集合。已有索引更换模型时，设置新的版本并重建所有租户的索引；若向量维度不同，还要换用新集合，索引器会拒绝将不同维度写入旧集合。修改 `.env` 后重新创建 API 容器，再执行索引命令，让新配置生效。生产内网若提供 HTTPS，可把向量地址改为企业域名并保持 `ALLOW_INTERNAL_MODEL_HTTP=false`。

## 运行参数

独立运行 API 镜像时，`PORT` 指定监听端口，缺省为 8000。Vercel Preview 在构建时读取 `STAGING_API_ORIGIN`，将同源 `/api` 转发到对应 HTTPS 测试后端。这两个变量按部署环境设置。 [staging 配置](cicd-and-staging.zh-CN.md)

`.env.example` 的第 6 组是可选的运行参数。`API_WORKERS=1` 表示一个 API 进程；每个进程最多使用 `DB_POOL_SIZE + DB_MAX_OVERFLOW` 个数据库连接，因此增加进程数前需核对 PostgreSQL 连接上限和模型服务额度。`QUESTION_RUN_BUDGET_SECONDS=45` 是软预算：每次模型调用按剩余时间设置超时，但已经发出的同步调用不能保证在第 45 秒强制中断。`MAX_SEARCH_CALLS=2` 控制单次问答的检索次数。

`LOGIN_MAX_FAILURES=5` 与 `LOGIN_WINDOW_SECONDS=60` 控制登录失败限速。内置计数器只在单个 API 进程内生效；多个进程或实例部署时，应在网关或共享存储设置统一限速。修改这些值后需要重新创建 API 容器，参见 README 中的 `.env` 重载命令。

## 线上生成模型的数据边界

使用线上 LLM 时，后端会把用户问题发送给该服务；答案生成时还会发送本次检索到、经 PostgreSQL 授权复核的文档片段。比较问题中的 Agent 也可能将获授权片段送给线上模型。Qdrant 和 PostgreSQL 仍在自己的部署环境，Embedding 请求仍发给你配置的向量服务，但这**不等于文档正文没有出网**。请只在企业数据政策允许的语料和账号中使用在线模式；若不允许文档片段离开内网，就在同一个 `.env` 中将 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` 和 `ALLOWED_MODEL_HOSTS` 改为私有 LLM 的配置。

## 检查配置

保存 `.env` 后，在仓库根目录运行以下命令；PowerShell 和 CMD 相同：

```text
docker compose up -d --build
docker compose exec api alembic upgrade head
curl.exe -i http://localhost:8000/health/ready
```

`ready=200` 表示数据库、Qdrant、模型配置及两个模型地址的 HTTP 可达性检查通过；它不保证模型 ID、Key 或实际推理一定正确。准备演示数据并建立索引后，用一个不含敏感数据的问题完成实际问答验证。若返回 503，先看 `docker compose logs api`；如果是真实推理失败，再检查模型 ID、Key、接口兼容性和服务端日志。
