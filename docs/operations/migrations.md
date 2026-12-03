# 数据库迁移

项目使用 Alembic 管理 PostgreSQL 表结构。当前迁移目录 `backend/migrations/versions/` 只有 `0001_initial.py`，它是新安装环境的完整初始结构。数据库的 `alembic_version` 表记录已应用的修订；重复执行 `alembic upgrade head` 不会重新创建表。

## 初始迁移包含什么

`0001` 创建用户、组、成员关系、文档、文档版本、授权、知识块、会话、消息、问答运行、运行步骤和反馈表，同时包含索引、外键和以下约束：

| 设计需求 | 初始结构中的实现 |
| --- | --- |
| 同一用户对同一次问答只保留一条反馈 | `feedback(run_id, user_id)` 的 `uq_feedback_run_user` 唯一约束 |
| 网络超时后安全重试同一次问答 | `runs` 的 `request_key`、`question_digest`、`response` 字段，以及 `runs(conversation_id, request_key)` 的 `uq_run_request_key` 唯一约束 |

项目起步期间，这两项设计曾分别写在 `0002_feedback_unique.py` 和 `0003_run_idempotency.py`。现在将它们合入 `0001`，让新数据库直接获得当前完整结构，不再先建立旧结构、随后修改同一批表。原 `0002` 在已有数据上还负责清理重复反馈；新数据库没有旧反馈数据，因此初始迁移不需要这一步。

## 新数据库如何初始化

从项目根目录执行：

```text
docker compose up -d --build postgres qdrant api
docker compose exec api python -m app.cli init
```

`init` 会先执行 `alembic upgrade head` 并检查账号。只有尚无账号时才交互式设置初始账号、写入本地示例文档并建立向量索引；已有任意账号时直接退出，提示 `docker compose exec api python -m app.cli reset-credentials`，不重复索引。该命令交互式重置单账号初始企业的标识、用户名和密码，保留文档与会话，并迁移向量租户标识；它不会修改数据库账号密码。只需要数据库结构时，可执行 `docker compose exec api alembic upgrade head`；迁移本身不会创建登录账号或文档。如果首次 `init` 在账号创建后、索引阶段失败，启动向量模型服务后执行 `docker compose exec api python -m app.cli index --tenant acme`，把 `acme` 换成实际企业标识。

## 已使用旧迁移链的开发数据库

如果本地数据库已经执行过旧 `0001 → 0002 → 0003`，它的表结构可能与合并后的 `0001` 相同，但 `alembic_version` 仍记录 `0003`。删除旧脚本后，Alembic 无法识别这个版本。**先备份数据库并核对结构与数据，再把版本标记改为 `0001`**；`stamp` 只改迁移标记，不会补建字段或约束。

在确认 `runs` 有 `request_key`、`question_digest`、`response` 三列，并且 `uq_run_request_key`、`uq_feedback_run_user` 两个约束存在后，从项目根目录执行：

```text
docker compose run --rm --no-deps api alembic stamp --purge 0001
docker compose run --rm --no-deps api alembic current
```

这只适用于**已经完整执行旧 `0003`**、且结构核对通过的数据库。仍停在旧 `0001` 或 `0002` 的数据库不能直接 stamp 到新基线；应先用旧迁移链升到 `0003`，核对结构后再切换代码并调整标记。可丢弃的纯开发数据库也可以在备份所需数据后重新初始化。不要为了合并迁移直接删除现有 PostgreSQL 数据卷。

这次合并后的 `0001` 是固定基线。以后任何表结构或数据修正都应新增 `0002` 等后续修订，并在本文记录原因、操作和数据影响。
