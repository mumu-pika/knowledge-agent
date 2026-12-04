# Knowledge Agent

<p align="left">
  <a href="./README.md"><img alt="English" src="https://img.shields.io/badge/English-d9d9d9"></a>
  <img alt="简体中文（当前语言）" src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-0969da">
</p>

面向企业文档的网页端和桌面端问答。答案基于当前用户有权阅读的已发布文档，并附可核查的来源。

## 问答如何运行

[![系统架构图：FastAPI 接收请求，由 LangGraph 编排检索和问答，并调用模型与数据服务。](docs/assets/system-architecture.zh-CN.png)](docs/assets/system-architecture.zh-CN.png)

## 快速启动

[![本地启动流程图：配置模型、选择按需或热更新、检查就绪、按需初始化，打开客户端并验证首条问答与引用。](docs/assets/quick-start.zh-CN.png)](docs/assets/quick-start.zh-CN.png)

在 Windows PowerShell 或 CMD 中，从仓库根目录运行 Compose 命令。

1. **准备 Docker 和模型。** 启动 Docker Desktop。缺少 `.env` 时，执行 `copy .env.example .env`，配置可用的生成模型和向量模型地址、模型 ID 与密钥。采用 Ollama 示例时，按需启动 Ollama，并在缺少模型时执行 `ollama pull bge-m3`。建立索引前先启动模型服务。
2. **任选一种启动方式。**

   按需启动 PostgreSQL、Qdrant 和 API。

   ```text
   docker compose up -d --build postgres qdrant api
   ```

   热更新同时启动后端和网页端。保持终端运行，后续命令在另一个终端执行。

   ```text
   docker compose -f compose.yaml -f compose.dev.yaml watch
   ```

3. **检查就绪并按需初始化。** 执行 `curl.exe -f http://localhost:8000/health/ready`。全新数据库需要示例账号和文档时，执行：

   ```text
   docker compose exec api python -m app.cli init
   ```

   按提示设置账号。命令会迁移数据库、写入示例数据并建立索引。已有账号时跳过 `init`。

4. **打开网页端或桌面端。** 按需启动模式下，执行 `docker compose up -d --build web`。热更新模式已启动网页端。访问 <http://localhost:3000>。

   开发桌面端时，先安装页尾分发说明中的 Tauri 前置环境，再执行：

   ```text
   cd frontend
   pnpm install --frozen-lockfile
   pnpm --filter @knowledge-agent/desktop tauri dev
   ```

5. **验证问答。** 登录后，若使用示例数据，可问“国内酒店每晚报销上限是多少？”，打开引用核对 **500 元/晚**。

## 文档

- [文档目录](docs/README.md) · [架构说明](docs/architecture/overview.md) · [执行计划](docs/plans/execution-plan.md)
- [环境变量](docs/operations/environment.md) · [部署与排障](docs/operations/deployment.md) · [桌面端分发](docs/operations/desktop-distribution.md)
- [CI/CD 与预发布](docs/operations/cicd-and-staging.zh-CN.md) · [数据库迁移](docs/operations/migrations.md) · [评测](docs/evaluation/guide.md)
