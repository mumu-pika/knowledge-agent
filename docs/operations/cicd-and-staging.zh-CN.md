# GitHub Actions 与 staging 发布

GitHub Actions 负责持续集成。Vercel Preview 提供 Web 预览，浏览器通过预览站点的 `/api` 访问独立测试后端。后端托管平台待选，生产保持手动发布。

## 当前工作流

[`ci.yml`](../../.github/workflows/ci.yml) 在 `push` 和 `pull_request` 时触发，未设置分支或路径过滤。两个作业独立运行，均使用 GitHub 托管的 `ubuntu-latest`。

| 作业 | 配置与检查 |
| --- | --- |
| `frontend` | 在 `frontend/` 使用 Node.js 24 和 pnpm 10.28.1。依赖缓存使用 `frontend/pnpm-lock.yaml`。运行冻结安装、工作区测试（含 Web 代理配置），并构建 Next.js Web 和桌面端 Vite 前端。 |
| `backend` | 在 `backend/` 使用 `uv` 冻结安装开发依赖，运行 Ruff、前后端契约一致性检查和 pytest。 |

前端 CI、Web 开发和生产镜像，以及桌面端开发均使用 Node.js 24。CI 的 pnpm 版本与 [workspace 清单](../../frontend/package.json) 的 `packageManager` 一致。后端 workflow 未显式固定 Python 版本，而后端镜像使用 Python 3.12 和 `requirements.lock`。工作流中的 `uv.lock` 检查与容器构建是两条路径，后端镜像验证留待发布方案确定后安排。

当前工作流到代码检查和构建为止。部署、真实模型评测和 Tauri 安装包构建需要独立的验收。旧运行中出现过 GitHub Action 自身的 Node.js 20 弃用提示。应用构建使用 `setup-node` 的 `node-version`，这个配置只指定后续构建命令所用的 Node.js 版本。 [GitHub Actions 工作流语法](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)

## 冻结安装故障与验证记录

提交 `50069d5` 的 dev 分支运行中，后端作业通过，前端在冻结安装时失败。Web 清单声明 `next: ^16.4.2`，锁文件中的声明是 `^16.4.6`，本地用相同的 pnpm 版本复现了 `ERR_PNPM_OUTDATED_LOCKFILE`。冻结安装要求依赖声明与锁文件一致。 [失败的前端作业](https://github.com/mumu-pika/knowledge-agent/actions/runs/47056702850/job/144081758832) · [pnpm 冻结安装说明](https://pnpm.io/10.x/cli/install#--frozen-lockfile)

Web 清单已同步为 `^16.4.6`，实际安装版本为 `16.4.6`。修改 workspace 依赖声明时，一并检查 `pnpm-lock.yaml`。 [CI 运行记录](https://github.com/mumu-pika/knowledge-agent/actions/workflows/ci.yml)

本地复查从仓库根目录进入 workspace，依次运行与 CI 相同的命令。

```text
cd frontend
pnpm install --frozen-lockfile
pnpm test
pnpm build
```

## Vercel Preview 控制台配置

1. 连接 GitHub 仓库，选择 Next.js，将 **Root Directory** 设为 `frontend/apps/web`，开启 **Include source files outside of the Root Directory in the Build Step**。构建会读取 `frontend/` 的 pnpm 清单和锁文件，以及 `packages/ui` 和 `packages/api-client`。选择 Node.js 24.x，设置 `ENABLE_EXPERIMENTAL_COREPACK=1`，使用仓库的 `vercel.json` 安装和构建命令。保留 Next.js 默认输出目录。 [Vercel Monorepo FAQ](https://vercel.com/docs/monorepos/monorepo-faq) · [构建与 Corepack 设置](https://vercel.com/docs/builds/configure-a-build)
2. 启用系统环境变量，确认 Preview 构建能读取 `VERCEL_ENV=preview`。后端就绪后，仅对 **Preview** 设置 `STAGING_API_ORIGIN=https://api-staging.example.test`（替换为实际 HTTPS origin，省略 `/api`），然后重建。保持 `NEXT_PUBLIC_DEMO_LOGIN` 关闭。尚未配置上游时，预览可加载页面，`/api` 不可用，登录与问答待验收。 [Vercel 部署环境](https://vercel.com/docs/deployments/environments) · [Vercel 系统变量](https://vercel.com/docs/environment-variables/system-environment-variables)
3. 将 Vercel **Production Branch** 设为 `main`，核对 `vercel.json` 中该分支的 Git 自动部署已禁用。用 `dev` 或 PR 分支生成 Preview。预览构建与 GitHub CI 独立触发，有测试后端访问权限的预览只开放给受信任的分支和评审者。生产上线时由人工使用生产环境变量从已验证提交重新构建，避免把带有测试 API rewrite 的预览产物直接提升到生产。 [Git 部署配置](https://vercel.com/docs/project-configuration/git-configuration)

Next.js 在构建时用 `STAGING_API_ORIGIN` 生成 `/api/:path*` rewrite。浏览器只访问当前预览域名，测试 API 地址由服务端构建配置提供。请求携带现有 Cookie 和 CSRF 头，FastAPI 为 `/api` 响应设置 `Cache-Control: private, no-store`，Vercel 外部 rewrite 缓存也已关闭。后端使用 `KA_COOKIE_SECURE=true`，登录 Cookie 保持 `Secure`、`HttpOnly` 和 `SameSite=Strict`。同源路径无需把每个 Vercel 域名加入后端 `WEB_ORIGIN`。Compose 和桌面端原有 API 地址配置可继续使用。 [Vercel 外部 rewrite](https://vercel.com/docs/routing/rewrites#disabling-caching-for-rewrites-to-external-origins) · [环境配置](environment.md)

## 通用后端部署

镜像构建上下文为 `backend/`，使用 [FastAPI Dockerfile](../../backend/Dockerfile) 和 `requirements.lock`。应用监听 `0.0.0.0:$PORT`，缺省端口 8000。平台提供端口时保留镜像默认启动命令。

| 环境配置 | 用途 |
| --- | --- |
| `PORT` | 容器监听端口。Render 和 Railway 可注入，Linux 主机也可自行设置。 |
| `DATABASE_URL` | 独立 staging PostgreSQL 的 `postgresql+psycopg://…` 连接串。按数据库提供方要求配置 TLS。 |
| `QDRANT_URL`、`QDRANT_COLLECTION` | 后端可访问的私网 Qdrant 地址和 staging 集合。为 Qdrant 启用持久存储，数据库和向量端口留在私网。 |
| `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` | 测试生成模型的兼容 API 基础地址、模型 ID 和密钥。 |
| `EMBEDDING_BASE_URL`、`EMBEDDING_MODEL`、`EMBEDDING_API_KEY`、`EMBEDDING_VERSION` | 测试向量模型的基础地址、模型 ID、密钥和索引版本。 |
| `ALLOWED_MODEL_HOSTS`、`ALLOW_INTERNAL_MODEL_HTTP` | 两类模型的主机名白名单。公网模型使用 HTTPS。仅在模型处于可信私网时按需允许 HTTP。 |
| `KNOWLEDGE_AGENT_SESSION_SECRET`、`KA_COOKIE_SECURE` | 通过平台秘密配置独立的至少 32 字符会话密钥，设置 `KA_COOKIE_SECURE=true`。 |

按同一 Git 提交执行下列步骤。

1. 确认该提交的 GitHub Actions `backend` 与 `frontend` 均通过。记录部署 SHA 或镜像摘要。后续是否启用平台自动部署，由平台选定后再接入。
2. 构建镜像，在同镜像、同环境配置下单次运行 `alembic upgrade head`。现有库先备份，迁移完成再切流。使用同镜像验证 `alembic current`。 [迁移说明](migrations.md)
3. 全新空库可在带交互终端的同镜像运行 `python -m app.cli init`，输入专用测试企业标识、用户名和新密码。该命令创建首个账号、合成文档并建立索引。已经导入获准测试文档时，运行 `python -m app.cli index --tenant <测试租户>`。需要权限验收时，准备权限不同的测试账号。 [评测指南](../evaluation/guide.md)
4. 启动 API，确认 HTTPS 地址可从 Vercel 访问。检查 `GET /health/live` 和 `GET /health/ready` 返回 200，再做实际问答。将 API origin 配到 Vercel Preview 并重建。

Linux 首次部署可在仓库根目录执行下列命令。例中的 `staging` 为已创建、且能解析数据库和向量库主机名的 Docker 网络。`/secure/staging.env` 为主机上的私有环境文件，例子使用容器缺省端口 8000。

```sh
image="knowledge-agent-api:$(git rev-parse --short HEAD)"
docker build -t "$image" backend
docker run --rm --network staging --env-file /secure/staging.env "$image" alembic upgrade head
docker run --rm -it --network staging --env-file /secure/staging.env "$image" python -m app.cli init
docker run -d --name knowledge-agent-staging-api --restart unless-stopped \
  --network staging --env-file /secure/staging.env -p 127.0.0.1:8000:8000 "$image"
```

Linux 上用 TLS 反向代理暴露 staging API，保留上一版镜像。迁移失败时先停止切流，镜像回退无法自动撤销已执行的数据库迁移。 [部署说明](deployment.md)

## 平台差异

| 平台 | 配置与 CI 门槛 |
| --- | --- |
| Render（候选） | Git 关联的 Docker Web Service 使用 `backend` 作为根目录，并使用该目录下的 Dockerfile。先手动执行迁移和索引。选择 Render 后可在控制台设置 `After CI Checks Pass`，核对 staging 分支与提交的检查。 [Render Docker](https://render.com/docs/docker) · [Render CI 集成](https://render.com/docs/deploys#integrating-with-ci) |
| Railway | Service Root Directory 设为 `/backend`，使用 Dockerfile。可用 Pre-Deploy Command 运行 `alembic upgrade head`。若启用 Git 自动部署，先确认 **Wait for CI** 已对实际 staging 分支生效。控制台未提供该门槛或尚未验证时，关闭自动部署，人工核对同一 SHA 的 CI 后发布。 [Railway Dockerfiles](https://docs.railway.com/builds/dockerfiles) · [Pre-Deploy](https://docs.railway.com/deployments/pre-deploy-command) · [Wait for CI](https://docs.railway.com/deployments/github-autodeploys#wait-for-ci) |
| Linux 云主机 | 使用单机 Docker 或已有 Compose 和反向代理。先人工核对同一 SHA 的两项 CI，再构建或拉取该提交的镜像。未来可用 CI 成功后的受控部署作业交接镜像摘要。 [项目部署说明](deployment.md) |

## 验收与待办

- **仓库已具备**：现有 CI、Vercel monorepo 构建配置、同源 rewrite 与缓存配置、可配置端口的 API 镜像，以及迁移、索引和冒烟步骤。
- **本地已验证**：从 `frontend/apps/web` 执行 Vercel 配置的 Corepack 冻结安装及预览构建命令，确认测试后端地址只用于 rewrite。前端 29 个测试和 Web、桌面前端构建通过，后端 49 个测试、Ruff 和 API 契约检查通过。用独立 PostgreSQL、Qdrant 和固定模型响应验证了镜像自定义端口、迁移、首次索引、就绪探针。在本地 HTTPS 和 Next.js 生产构建下，用 Edge 验证了同源登录、Cookie 属性、刷新恢复、答复与引用、缺少 CSRF 时拒绝写入，以及退出后会话返回 401。
- **控制台待配置**：关联 Vercel 项目并确认 Preview 构建实际使用 workspace 锁文件。确定后端平台、配置私网依赖及 HTTPS 入口，再设置 Preview 的 `STAGING_API_ORIGIN`。验证后端发布确实以同一提交 CI 通过为条件。
- **托管环境待验收**：在 Preview 登录，检查会话 Cookie 属于预览域名且有 `Secure`、`HttpOnly`、`SameSite=Strict`；刷新恢复会话，带 CSRF 发起问答并打开引用。换低权限账号检查受限引用不可见。退出后再次刷新，确认回到登录页，`GET /api/auth/session` 返回 401。浏览器网络请求应始终指向当前 Preview 的 `/api`，并检查认证响应未被 CDN 缓存。
