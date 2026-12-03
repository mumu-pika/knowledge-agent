# Knowledge Agent 执行计划与验收状态

**目标：** 交付可私有部署的企业知识问答首版，支持网页端和桌面端登录、对预置授权文档问答、可追溯引用及离线评测。

**架构：** FastAPI 是统一入口；PostgreSQL 是文档、版本和权限的权威库；Qdrant 是自部署向量索引。LangGraph 编排领域 Harness，LangChain Agent 只在比较路径执行受限检索；通用 LLM 和 Embedding 服务由企业提供。设计详见[架构说明](../architecture/overview.md)。

**技术栈：** Python 3.12、FastAPI、SQLAlchemy、Alembic、LangGraph、LangChain、PostgreSQL 17、Qdrant、Next.js、React、Tauri 2、Docker Compose。

## 范围与验收口径

首版以“文档及授权已存在于数据库”为前提。录入后台、文件上传、OCR、审批、SSO、后台索引队列、生产高可用和桌面自动更新属于后续阶段。每个完成状态仅表示对应代码或本地验证已完成；接入真实模型及企业环境的验收单独列出。

默认部署目标仍是私有模型；经数据治理允许时，可以依照[环境配置参考](../operations/environment.md)将生成模型改为线上 API，向量模型保持自部署，并在验收时记录出网数据范围。

## 实施阶段

| 阶段 | 具体工作与产物 | 当前状态 | 验收依据 |
| --- | --- | --- | --- |
| 1. 基础设施 | 建立新仓库、锁定依赖、Compose 启动 PostgreSQL/Qdrant/API/Web、迁移和健康检查 | 已实现；本地启动已验证 | `compose.yaml`、`backend/migrations/`、`/health/live`、`/health/ready` |
| 2. 数据与权限 | 用户、组、文档、版本、授权、会话、运行记录表；演示账号和文档 | 已实现；迁移和演示数据已验证 | `backend/app/db/models.py`、`backend/app/cli.py` |
| 3. 认证与会话 | 网页 Cookie/CSRF、桌面 Bearer、会话归属校验 | 已实现；自动化测试通过 | `backend/app/auth/`、`backend/app/api/`、`backend/tests/test_auth_api.py` |
| 4. 索引与授权检索 | 从已发布版本生成向量；Qdrant 候选经 PostgreSQL 当前版本和 ACL 复核 | 已实现；本地 Qdrant 与模拟模型验证通过 | `backend/app/knowledge/`、`backend/tests/test_index_and_retrieval.py` |
| 5. 领域 Harness | 模型选路、简单检索、比较路径有限 Agent、生成、引用校验、运行记录 | 已实现；模拟私有模型端到端测试通过 | `backend/app/harness/`、`backend/tests/test_private_flow.py` |
| 6. 双端界面 | 共用 API 客户端与 UI、Next.js 网页端、Tauri 桌面端 | 首版与主题、组件改造均已实现。验证范围见[双端 UI 改造计划](#双端-ui-改造计划) | `frontend/packages/`、`frontend/apps/` |
| 7. 评测 | 示例题集、RAG/Agent/Harness 三种配置与汇总指标 | 工具已实现；正式论文数据集及真实模型结果待产出 | `backend/app/evaluation/`、`backend/evaluation/` |
| 8. 企业环境验收 | 接入选定的生成模型和私有 Embedding、完整问答、权限回归、安装包、容量与备份演练 | 待目标环境和模型服务 | 下方验收清单 |

## 企业环境执行顺序

### A. 准备私有模型与环境

- [ ] 确定获准使用的线上或企业内网通用 LLM、私有 Embedding 服务地址、模型名、凭据和调用限制；确认二者提供兼容 OpenAI 的接口。
- [ ] 确认 API 容器可解析并访问这两个地址；设置 `.env` 中的模型变量、`ALLOWED_MODEL_HOSTS`、数据库密码和会话密钥。
- [ ] 确认预置的文档、发布版本、用户组和授权数据均在 PostgreSQL；演示环境可使用 `seed-demo`，企业环境不使用演示账号。

### B. 部署及建立索引

- [ ] 在仓库根目录执行 `docker compose up -d --build` 和 `docker compose exec api alembic upgrade head`。
- [ ] 对每个目标租户执行 `docker compose exec api python -m app.cli index --tenant acme`，其中 `acme` 换成实际租户 ID。
- [ ] 检查 `docker compose ps`、`/health/live`、`/health/ready`；所有依赖就绪后 `/health/ready` 应返回 200。

### C. 功能与安全验收

- [ ] 用不同部门账号分别登录网页端与桌面端，核对同一问题的可见文档范围和引用来源。
- [ ] 验证他人会话不可访问；撤销授权或撤回版本后，检索、来源读取和历史答案均不再展示失效内容。
- [ ] 验证简单问题、跨文档比较、证据不足和模型不可用时的响应与运行记录。
- [ ] 在实际 API 域名下设置桌面端允许地址并构建安装包，完成安装后的登录和问答验证。

### D. 论文与生产化验收

- [ ] 固定文档快照、用户权限、模型版本、Embedding 版本、题集和检索预算，运行三种问答配置；人工复核事实正确性与引用支持度。
- [ ] 记录延迟、调用量、授权阻断、引用正确率等结果及实验条件；在隔离模拟数据上复现实验。
- [ ] 完成数据库与 Qdrant 备份恢复演练、并发压测、TLS/反向代理、日志留存和桌面包签名流程。

## 当前可复现的验证

后端 18 项测试及 Ruff 检查通过；前端共享包测试通过；API/Web 镜像构建成功；Tauri Windows 发布程序构建成功。本地 Compose 启动后，网页与 `/health/live` 返回 200，数据库迁移成功。使用示例模型域名时 `/health/ready` 返回 503，属于尚未接入私有模型服务的预期结果；这不等于真实模型问答已验收。

## 后续开发顺序

企业文档管理后台先接入现有文档、版本与授权表，再实现上传、解析、审核、发布和索引触发。随后按实际规模增加异步索引、SSO、高可用、混合检索或重排，并用固定评测集衡量新增能力的收益。开发前应分别明确接口、权限规则及验收用例。

## 双端 UI 改造计划

**状态**　已实现。登录页使用眼睛图标切换密码可见性，共享主题与基础组件已用于登录、会话、问答和引用界面。双端验证范围见本节末尾。

### 组件职责与依赖

| 层 | 职责 |
| --- | --- |
| Radix Primitives | 提供菜单、弹窗、侧滑面板和 Tooltip 所需的键盘导航、焦点管理和无障碍语义。 |
| shadcn/ui（Radix 版本） | 按需将组件源码引入 `frontend/packages/ui/src/components/`，提供按钮、输入框、菜单等组件结构和样式。简单表单控件采用原生输入和按钮。 |
| `@knowledge-agent/ui` | 维护主题、Lucide 图标和产品组件。登录组件管理密码可见性和提交状态，会话与问答组件负责交互、文案与 API 调用。 |

Next.js 和 Tauri 继续从 `@knowledge-agent/ui` 导入 `KnowledgeApp` 和共享样式。业务组件按需引用基础组件，基础组件在需要时引用 Radix。基础组件先保留在共享包内，等独立前端需要直接复用时再评估拆包。网页端保留 Cookie/CSRF，桌面端保留内存 Bearer，引用是否可访问继续由服务端判断。

参考 [shadcn/ui Monorepo](https://ui.shadcn.com/docs/monorepo)、[主题配置](https://ui.shadcn.com/docs/theming)、[Input Group](https://ui.shadcn.com/docs/components/radix/input-group)和 [Radix 无障碍说明](https://www.radix-ui.com/primitives/docs/overview/accessibility)。

### 主题与布局

以暖灰背景、白色卡片和低饱和绿为主。默认浅色，深色主题在最后一阶段交付。两端使用同一组 CSS 变量。正文 14–15 px，答案行高 1.7–1.8，表单控件高 42–44 px。次要操作统一使用线性图标，并提供可识别的无障碍名称。

| 用途 | 浅色 | 深色 |
| --- | --- | --- |
| 页面背景 | `#F6F7F4` | `#151B17` |
| 卡片、输入和阅读面板 | `#FFFFFF` | `#1C241E` |
| 正文 | `#1F2722` | `#ECF1EB` |
| 次级文字 | `#546158` | `#AEBBB0` |
| 分隔线 | `#D9E0D9` | `#344139` |
| 输入边界 | `#87978B` | `#718478` |
| 主按钮与按钮文字 | `#28563F` / `#FFFFFF` | `#A9D5B7` / `#14231A` |
| 焦点描边 | `#2E6949` | `#9ACDAA` |
| 悬浮与选中底色 | `#E6EFE7` | `#293C30` |
| 错误文字 | `#A33131` | `#FF9B9B` |

### 实施与阶段验收

#### 1. 共享主题与登录

- [ ] 在 `frontend/packages/ui` 接入 shadcn/ui（Radix 版本）、Tailwind CSS 和 Lucide，将主题变量集中到共享样式。按需引入 `Button`、`Input`、`InputGroup` 和 `Alert`，更新 `frontend/pnpm-lock.yaml`。在 Next.js 与 Vite 中验证共享源码扫描、样式导出和旧样式共存，并检查 Compose 的 Web 开发和生产镜像。
- [ ] 保留居中登录卡片和企业标识、用户名、密码标签。用 `InputGroup` 组合密码输入框与尾部眼睛图标，密码显示状态用眼睛和带斜线的眼睛区分。「显示密码」和「隐藏密码」作为无障碍名称。账号凭据错误放在表单内，网络或服务故障保留可见的状态提示。
- [ ] 更新 `frontend/packages/ui/src/index.test.tsx` 中的登录用例，验证预填仍由配置控制、密码初始和提交时为掩码、切换不提交表单或清空输入。两端手动验证悬浮、焦点、Tab 到达按钮和 Enter / Space 切换。

#### 2. 会话菜单与引用面板

- [ ] 侧栏保留「新建对话」、历史列表和退出入口，以淡绿底标记当前会话。用 `DropdownMenu` 承载重命名与删除，用 `AlertDialog` 确认删除。验证键盘能打开菜单、移动和选择，Escape 关闭后焦点回到触发处。删除失败时保留会话并显示错误。
- [ ] 宽屏将引用与对话并排呈现，窄屏用 `Sheet` 展示文档标题、段落和正文。验证关闭面板后仍处于原会话和滚动位置。引用撤权或失效时，面板显示不可访问状态，已加载的旧正文随之清除。

#### 3. 问答区与深色主题

- [ ] 简化空状态，保留一条必要引导和输入框。答案用单栏排版，复制与反馈置于回答底部。沿用 API 返回的引用顺序，把引用入口放在所属答案附近。有明确的段落级引用映射时再做段内定位。
- [ ] 用可访问的忙碌状态提示正在生成回答，分别呈现需要澄清、证据不足、服务不可用及可识别的超时错误。验证 Enter 发送、Shift+Enter 换行、发送期间阻止重复提交，以及重试后问题和会话保持正确。
- [ ] 应用深色变量，检查登录、会话、问答、引用与弹层在浅深两种主题下的文本和焦点对比度。用网页端窄屏和常规桌面窗口检查布局、长标题和长回答的换行。

每阶段在 `frontend` 运行 `pnpm test` 和 `pnpm build`，并记录本地 Web 与 Tauri 验证结果。最终以登录、切换会话、发送问题和查看引用的双端实测作为验收依据。
