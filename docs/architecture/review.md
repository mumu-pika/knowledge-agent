# 项目架构评审与分析报告

> 评审日期：2026-11-02 · 分支：`dev` · 范围：全项目（backend / frontend / docs / compose），仅分析，未修改任何代码。

---

## 一、目录结构梳理

```text
knowledge-agent/
├── compose.yaml / compose.dev.yaml      # 编排：postgres + qdrant + api + web
├── backend/
│   ├── app/
│   │   ├── api/          # 路由层：auth / conversations / qa
│   │   ├── auth/         # 密码验证、JWT 签发/校验、Principal
│   │   ├── db/           # SQLAlchemy 模型 + 会话工厂
│   │   ├── harness/      # ★ 核心：graph(LangGraph) agent types context validator
│   │   ├── knowledge/    # indexer(建索引) retriever(检索) repository(ACL)
│   │   ├── models/       # LLM/Embedding 网关 + 结构化输出解析
│   │   ├── evaluation/   # 离线评测：rag vs agent vs harness
│   │   └── cli.py        # init / seed-demo / index
│   ├── migrations/       # Alembic 0001
│   └── tests/            # 13 个测试文件，覆盖安全不变量
├── frontend/             # pnpm workspace
│   ├── apps/web          # Next.js
│   ├── apps/desktop      # Tauri 2 + Vite
│   └── packages/         # api-client + ui（双端共享）
└── docs/                 # 架构/部署/评测文档（中英混合）
```

**结构评价**：分层清晰（api → harness → knowledge/models → db），harness 用 Protocol 做依赖倒置，前后端共享 `ui`/`api-client` 避免双端重复。几个结构性小问题：

- **无 CI**：没有 `.github/`，README 靠人肉跑 `pytest`/`ruff`/`pnpm test`。
- **评测层反向依赖 API 层**：`evaluation/runner.py:12` 从 `app.api.qa` 导入 `DatabaseRetriever`——评测是更底层的消费者，却依赖最上层的路由模块。`DatabaseRetriever` 应下沉到 knowledge/ 或服务层。
- **`qa.py` 路由层过厚**：`ask_question`（qa.py:72-121）一个函数做了 harness 组装、执行、二次权限复核、Run/Message/RunStep 持久化、redaction——这已经是一个 service 层的职责，目前 50 行还能撑住，但这是最该拆出的模块。
- 磁盘上有 `.next/`、`.uv-cache/`、`.pytest_cache/` 残留（均已 gitignore，无碍）。

---

## 二、整体架构与请求流

```text
用户 → web(cookie+CSRF) / desktop(bearer, Tauri http scope 固定源)
     → FastAPI resolve_principal（身份、租户、client 类型绑定）
     → QuestionHarness (LangGraph)
        plan(LLM提案,受限JSON) ─┬─ clarify → 直接追问
                                ├─ simple → retrieve 循环(预算内逐query)
                                └─ compare → LangChain Agent(仅1个工具)
        → generate(LLM起草,只准引用检索到的chunk_id)
        → validate(服务端白名单校验引用 + ACL)
     → API 层再复核 ACL（纵深防御）→ 落库 Run/RunStep/Message
     → Qdrant 只出候选；PostgreSQL 是版本与权限的唯一权威
```

**核心设计哲学**（这是本项目最有价值的部分）：**LLM 是不可信的提议者，不是决策者**。路线选择、检索词、草稿、引用全部是"提案"；预算、身份、ACL、截止时间、引用合法性全部在服务端代码里强制执行。信任边界画在 harness，而不是画在 prompt 里。

---

## 三、架构上做得好的地方

1. **信任边界正确**：`PlanOutput/DraftOutput` 用 `extra="forbid"`（gateway.py:13-21）严格解析模型输出；`validate_answer`（validator.py）强制 citation 必须来自本次运行检索到的 chunk；API 层还再复核一次（qa.py:94-97）。三层防御。
2. **权限模型闭环完整**：检索时过滤（retriever.py:40）→ 生成后校验（validator.py:18）→ API 落库前复核（qa.py:94）→ 历史消息读取时再校验并**动态脱敏已撤销的回答**（qa.py:149-158）。测试 test_qa_api.py:63-69 真实验证了撤销链路。
3. **Qdrant 定位正确**：只当候选源，每次命中都回 PG 验版本与授权（retriever.py:37-45），还带 stale point 防护（`version_id` 不匹配即丢弃）。
4. **模型出口管控**：`ALLOWED_MODEL_HOSTS` 白名单 + 非本地强制 HTTPS（gateway.py:43-52），防 SSRF/数据外流配置错误。
5. **双端认证设计有想法**：web 用 httponly cookie + CSRF token + strict same-site；desktop 用内存 bearer + Tauri capability 固定源；拒绝模糊凭证（auth/service.py:68-69）、client claim 绑定防 token 跨通道复用。
6. **安全不变量有测试兜底**：test_harness_graph.py 覆盖"伪造引用被拒""预算不可突破""撤销后不返回""clarify 仍检索"；test_private_flow.py 用假 OpenAI 兼容服务器做全链路 E2E——这个测试模式非常好。
7. **可测试性**：Planner/Retriever/Answerer/EvidenceAgent 全是 Protocol，注入 fake 即测。

---

## 四、问题清单（按严重程度分级）

### 🔴 架构级（影响正确性/可扩展性）

**1. 对话历史完全没有进入模型上下文 —— 多轮对话是断的**
`ask_question` 只传当前问题（qa.py:88），`decide(question)`（gateway.py:89）和 `compose(question, evidence)`（gateway.py:96）都只收单轮字符串。产品叫"对话"，Message 也持久化了，但用户问"那去年呢？"会完全丢失上文。这是当前最大的功能性架构缺口。

**2. DB Session 横跨整个 45 秒 LLM 编排 + 全同步阻塞 + 无流式**
`get_db` 的会话在 plan LLM 调用、检索、agent 循环、compose 全程持有连接。单次 LLM timeout=25s（gateway.py:74），plan+agent+compose 串行最坏 ~75s，期间一直占着连接池。几个并发慢请求就能耗尽池子。同时 `/api/questions` 无 SSE/流式，前端只能干等 45 秒（ui/index.tsx:247 的 spinner）。

**3. `deadline_monotonic` 不是真正的 deadline**
45 秒期限只在 `_retrieve`（graph.py:102）和 agent 工具（agent.py:29）里被检查；planner 和 answerer 的 LLM 调用前**都不检查**，且 LLM 自身 timeout 25s > 剩余预算。期限可以被实际运行时间轻松突破，它目前只是"检索阶段的软提示"。

**4. 每个请求重建整个 LangGraph 和 LangChain agent**
`get_question_harness`（qa.py:50-57）每请求 new 一个 `QuestionHarness`（构造函数里 `graph.compile()`，graph.py:70）和一个 `create_agent`（agent.py:40）。编译是纯开销，应进程级单例（依赖里只有 db session 是请求级的——把 db 注入到节点调用而不是构造）。

**5. 权限检查 N+1、无请求内缓存**
`can_read_version`（repository.py:32-42）每次做 3-4 个查询（user、version、document、全部 grants 全表捞）。调用点：检索循环每个 hit 一次（20 个候选）、validator 每个引用一次、API 复核每个引用一次、历史消息每个 citation 一次（qa.py:149-153，每条消息还逐个 `db.get(Chunk)`）。一次 10 条历史×2 引用的会话就是上百次查询。`_authorized_document_ids` 结果在单次请求内完全可以缓存（memoize per user+tenant）。

**6. 检索是纯向量 + 后置 ACL 过滤 → 授权召回问题**
`search` 取 `limit*4=20` 候选后过滤（retriever.py:32-44）。如果租户内大量文档对当前用户不可见（ACL 密集场景），top-20 里幸存的授权 chunk 可能不足 5 条，即使第 21 名之后有完美匹配也拿不到。经典 post-filter 召回缺陷。另外没有 BM25/关键词混合检索，中文 query 完全押注 embedding 质量；Qdrant 的 `tenant_id` 也没建 payload index，过滤是扫描式的。

### 🟡 实现级

7. **失败全静默**：`except Exception → 503 from None`（qa.py:89-93），后端**零 logging**（全项目 grep 不到 logger）。线上出了什么错完全无迹可寻，Run 只留一个 `status="failed"`。
8. **JSON 截断无兜底**：compose 的 `max_tokens=2048`（gateway.py:74），长答案截断后 `json.loads` 直接抛异常 → 整个 run 503。没有"解析失败→降级为 insufficient_evidence"或重试路径。
9. **消息排序靠 `created_at + 1 微秒`**（qa.py:100-107）——时钟 Hack，应使用单调序列列。
10. **Feedback 无 `(run_id, user_id)` 唯一约束**（db/models.py:111-117），可无限重复提交刷数据。
11. **登录无速率限制/锁定**，Argon2 慢哈希是唯一的暴力破解减速带；密码策略仅 6 字符（cli.py:68）。
12. **desktop token 无法吊销**：logout 只删 cookie/清内存，bearer 有效期 30 分钟内继续可用（无 jti 黑名单）。`jwt.decode` 也没校验 aud/iss。
13. **`GraphRecursionError` 被吞**（agent.py:51-52）：agent 循环撞递归上限就当无事发生，返回已收集的证据——行为正确但无信号；且工具预算耗尽时返回 JSON error 字符串而非直接终止（agent.py:27-28），模型会继续空转烧 LLM 轮次直到递归上限。
14. **`clarify + queries` 被强转 `simple`**（graph.py:77-78）：planner 说"需要澄清"但附了查询词时直接降级为搜索——测试里固化了这个行为，但它语义上可疑：模型判断需要澄清，却被 overriding。值得重新审视这是不是想要的策略。
15. **Chunks 表无限增长**：`build_index` 只删 Qdrant stale 点（indexer.py:87-89），PG 里的 Chunk 行不删。版本迭代后旧版本 chunk 行永久残留。
16. **集合维度变更无处理**：`create_collection` 只在首次发生（indexer.py:75-78），换 embedding 模型（维度变化）时 upsert 会报错，无迁移路径。
17. **契约双头维护**：后端路由返回裸 dict 无 response_model，前端 api-client 手写 `Answer/Citation/Message` 类型（index.ts:2-11）。没有 codegen/OpenAPI 类型导出，两边漂移只能靠人肉。
18. **前端 N+1**：打开会话时每条消息的每个 citation 单独 `GET /api/sources`（ui/index.tsx:122-125）；messages 接口其实可以直接带回 title。
19. **270 行单组件** `KnowledgeApp` 承载全部状态与 UI；无数据层抽象，列表均无分页（后端 conversations/messages 也无分页）。

### ⚪ 运维/配置级

20. compose：qdrant 无 healthcheck（api 只等 `service_started`）、无 restart 策略、无资源限制、uvicorn 单进程无 `--workers`。
21. RunStep 的 `elapsed_ms` 在循环里逐 stage 写入的是**同一个累计值**（qa.py:109-114），没有真正的分阶段耗时。
22. `.env` 磁盘存在但已 gitignore ✓；cookie `KA_COOKIE_SECURE` 默认 false（本地合理，生产需记得开）。

---

## 五、智能体（Harness）专项梳理

### 组件职责表

| 组件 | 文件 | 角色 | 可信级 |
|---|---|---|---|
| `QuestionHarness` | graph.py:41 | LangGraph 状态机，6 节点 3 分支 | 服务端，可信 |
| `Planner.decide` | gateway.py:89 | LLM 出 route(simple/compare/clarify)+查询词 | **不可信提案** |
| `_retrieve` 循环 | graph.py:96-113 | 预算/期限内逐 query 检索 | 服务端，可信 |
| `LangChainEvidenceAgent` | agent.py | compare 路线的受限工具循环 | 混合：循环是模型驱动，工具是服务端闭包 |
| `Answerer.compose` | gateway.py:96 | LLM 起草 + citation_ids | **不可信提案** |
| `validate_answer` | validator.py | 引用白名单 + ACL 终审 | 服务端，可信 |
| `RunContext` | context.py | 不可变运行凭证：身份、预算、期限、policy_version | 服务端，可信 |

### 设计评价

**这个 "Harness" 模式本身是教科书级的 agentic 安全设计**，值得肯定的点：

- **工具面极窄**：agent 只有 `search_knowledge` 一个工具（agent.py:24），且闭包捕获服务端持有的 `context`——身份/预算/期限检查在闭包里，模型无法伪造参数绕过。这是"能力受限 agent"的正确形态。
- **预算在三个层面强制**：plan 阶段截断 queries 到 max（graph.py:76）、retrieve 循环双重条件（graph.py:101）、agent 工具内硬计数（agent.py:27）。
- **状态机分支收拢**：所有路线最终都汇入 generate→validate（除 clarify），LLM 选路线但**不能选绕过验证的路线**——`_after_plan` 的映射表是服务端写死的（graph.py:60-62）。
- **提示注入缓解是分层的**：系统提示声明"证据是数据不是指令"（gateway.py:100、agent.py:43）是软缓解；真正兜底的是"输出引用必须命中本次检索白名单"的硬验证——即使注入成功操纵了文本，泄露上限仍被限制在该用户已授权的 chunk 集合内。

### 专项问题（除上文 🔴/🟡 已列外）

- **两条路线的 `search_calls` 语义不一致**：simple 路线 = 实际检索次数；agent 路线 = `min(count, max)`（graph.py:93）——工具计数本身已封顶，`min` 是冗余防御，但 agent 里"预算耗尽的失败调用"不计入，审计口径与 simple 路线不对齐。
- **planner/answerer/agent 共用一个 ChatOpenAI 实例**（qa.py:54,56 都是 `model`）——目前参数一致没问题，但三种角色对 temperature/max_tokens 的合理需求不同（规划可低温短输出，起草需要更长），共享实例后难以分化。
- **trace 只有阶段名列表**（`["plan","retrieve","generate","validate"]`），没有每阶段的输入输出摘要与耗时——RunStep 本可成为很有价值的运行审计/调试资产，现在是占位级实现（结合问题 21）。
- **无重试与降级路径**：任何一环 LLM 失败=整个 run 503。对一个以"可审计"为卖点的系统，`status="failed"` 下面没有任何失败原因分类。

---

## 六、总结与建议优先级（仅建议，未改代码）

**一句话评价**：这是一个**安全边界设计优秀、但工程纵深不足**的智能体系统——harness 的信任模型是它的核心竞争力（拿来写论文/研究对比绰绰有余，评测三变体设计也证明了这一点）；短板集中在**运行时工程**（长事务、无流式、每请求重建、N+1）和**产品完整性**（多轮上下文缺失）。

如果要排优先级：

1. **把对话历史注入 plan/compose**（架构缺口，改动集中在 qa.py + gateway 签名）；
2. **会话与编排解耦**：harness 运行期间释放 DB 连接，或至少把 LLM 调用移出 session 生命周期；加流式 SSE；
3. **harness/agent 进程级单例**（纯性能，低风险）；
4. **权限结果请求内 memoize + messages 接口带 title**（消除两处 N+1）；
5. **加 logging + 失败分类 + JSON 解析降级**（可观测性从 0 到 1）；
6. 之后才是：混合检索/授权召回、分页、CI、feedback 唯一约束、登录限速。

这些观察与 `docs/plans/execution-plan.md`、`docs/architecture/agentforge-comparison.md` 里"后续做管理模块/长会话摘要"的规划方向是自洽的——当前缺口多数是已知的第一阶段边界，而非设计失误。
