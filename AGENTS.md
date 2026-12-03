# Knowledge Agent 仓库协作规范

本文件适用于整个仓库。修改子目录前先读该目录适用的 `AGENTS.md`。进入 `frontend/apps/web/` 时，按其规则查阅当前安装版本的 Next.js 文档，保留 Next.js 自动维护的规则块。

## 工作范围与计划

- 开始前用 `git status --short` 检查工作区，保留已有改动和暂存内容。未经明确授权，避免提交、推送或执行会删除本地数据的命令。
- 从 [文档索引](docs/README.md) 找到对应说明。核对任务状态时，结合 [执行计划](docs/plans/execution-plan.md)、[优化计划的执行记录](docs/architecture/optimization-plan.md#本次执行记录)、现有代码和验证结果。原始检查项保留的是计划，完成状态以实现和验证证据为准。
- 修改保持在任务范围内，复用对应层的现有逻辑。更新计划状态时注明验证范围和证据，分别记录自动化测试、本地集成和目标环境验收结果。
- 首版接收 PostgreSQL 中已发布且已授权的企业文档。文档管理、上传解析、审批、SSO、后台索引、高可用和桌面自动更新按各自任务推进。

## 代码与契约

- 后端使用 `uv`、pytest 和 Ruff，遵循 `backend/pyproject.toml`。路由放在 `backend/app/api/`，问答事务与持久化放在 `backend/app/qa/`，编排和预算放在 `backend/app/harness/`，授权检索放在 `backend/app/knowledge/`，模型调用经 `backend/app/models/`。保持数据库事务短小，在 LLM、Embedding 和 Qdrant 网络调用前释放已完成的读事务。
- 前端使用 `frontend/` 的 pnpm workspace。共用交互和 API 调用分别放在 `frontend/packages/ui/` 和 `frontend/packages/api-client/`，平台差异留在对应应用。API 契约变更先更新 FastAPI 响应模型，从 `backend/` 运行 `uv run python scripts/generate_frontend_contracts.py`，将生成的 `contracts.ts` 纳入同一变更。
- 数据库的 Alembic `0001` 是固定基线。表结构或数据修正使用后续迁移，同时更新 SQLAlchemy 模型，验证空库和已有数据的升级路径，并记录数据影响及操作步骤。参见 [迁移说明](docs/operations/migrations.md)。
- 有依赖变更时同步维护相关锁文件。后端核对 `backend/uv.lock` 与容器实际使用的 `backend/requirements.lock`，前端维护 `frontend/pnpm-lock.yaml`。启动、配置或验证命令发生变化时，同步维护 `README.md`、`README.zh-CN.md` 及对应运行文档。

## 权限与数据

- PostgreSQL 是租户、当前发布版本和文档授权的权威来源。Qdrant 返回候选，服务端按当前租户、用户及组授权复核。检索结果送入模型之前、答案落库之前，以及历史回答、幂等重放和来源返回之前，保留相应的授权复核。
- 将模型输出、检索文档和会话历史视为不可信输入。服务端限定工具、检索次数、超时和历史大小，答案引用须来自本次已授权证据。评测分别衡量引用授权、预期文档召回和事实支持。
- 保持网页端 Cookie/CSRF 与桌面端内存 Bearer 的认证边界。变更桌面 API 地址时同步校准 `VITE_API_URL` 与 Tauri capability 的允许来源。
- 凭据只通过环境配置提供，示例使用占位值。日志、测试、提交和评测产物中避免泄露密码、令牌、完整提示词和企业文档正文。外部模型仅接收已获准传输的数据。

## 验证

- 后端变更在 `backend/` 运行下列检查。新环境先执行 `uv sync --frozen --group dev`。

  ```text
  uv run --no-sync ruff check app tests
  uv run --no-sync python scripts/generate_frontend_contracts.py --check
  uv run --no-sync pytest -q
  ```

- 前端变更在 `frontend/` 运行 `pnpm test` 和 `pnpm build`。新环境先执行 `pnpm install --frozen-lockfile`。涉及 Tauri 壳或分发时另做原生构建与安装验证，参见 [桌面端分发说明](docs/operations/desktop-distribution.md)。
- 变更认证、检索、历史或问答时，验证受影响的租户隔离、撤权、版本撤回、引用和重试路径。使用隔离数据进行测试。模型、索引和部署变更按 [部署说明](docs/operations/deployment.md) 验证就绪与实际问答。
- 涉及问答或检索效果，使用 [评测说明](docs/evaluation/guide.md) 的固定数据快照和模型配置对比结果。交付时列明实际运行的检查以及尚待验证的项。
