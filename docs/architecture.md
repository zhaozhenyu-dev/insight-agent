# InsightAgent 架构

## 项目目标

让业务用户通过自然语言完成安全、可追踪、可验证的数据分析。

用户提出问题后，系统会查找相关的表、字段和指标口径，选择工具，生成并校验 SQL（数据库查询语言），查询只读数据库，并根据真实结果决定继续分析、要求澄清、纠正错误或停止。

## 六层数据流

```text
React / TypeScript（前端页面）
        ↓
FastAPI（后端接口框架）
        ↓
LangGraph（Agent 状态图）
        ↓
Tools（Agent 可调用的工具）
        ↓
PostgreSQL（数据库与指标元数据）
        ↓
Trace（执行追踪）、日志、评测与监控

```

## 一次正常问数

```text
用户：为什么最近 90 天华东地区 GMV 下降？
  → FastAPI 验证用户和 Workspace（工作空间）
  → Agent 检索相关表、字段和 GMV 口径
  → 指标存在多个口径时要求用户澄清
  → 生成分析计划
  → 生成 SQL
  → sqlglot（SQL 语法树工具）校验只读和安全边界
  → 只读数据库账号执行查询
  → Observation（工具返回的真实结果）返回数据
  → Agent 判断结束或继续下钻
  → 返回图表、结论、SQL、指标定义和 Trace
```

## 当前受控 Agent 状态图

```text
START
  → search_catalog
      ├─ 多个指标口径 → clarify → END
      ├─ 无匹配资产 → no_results → END
      └─ 候选资产明确
           → generate_sql
           → validate_sql
               ├─ 不通过且仍有修复预算 → generate_sql
               ├─ 不通过且预算耗尽 → fail → END
               └─ 通过
                    → execute_sql
                        ├─ 可修复数据库错误 → generate_sql
                        ├─ 超时或不可修复错误 → fail → END
                        └─ 成功
                             → generate_answer → END
```

- 模型只生成 SQL 和基于数据库行组织回答，不直接访问数据库。
- 目录检索、歧义识别、AST 校验、只读执行和停止条件由确定性代码控制。
- 每次运行保存 `query_runs` 和 `agent_steps`，记录状态、SQL、结果摘要、耗时与停止原因。
- Tool Registry 为 `search_catalog`、`ask_clarification`、`validate_sql`、`execute_readonly_sql`、`finish` 提供统一输入 Schema；所有工具由状态图按权限执行，模型不能直接调用数据库工具。
- Agent 记录输入与输出 Token；达到 12000 Token 预算后不再调用模型，已有数据库行通过确定性回答降级返回。
- 每个 HTTP 请求生成 `request_id`，Agent 运行生成 `trace_id`，结构化 JSON 日志贯穿请求、节点、SQL 和审计日志。
- Prometheus 指标记录 HTTP 请求量/耗时、Agent 状态/耗时、Token 和 SQL 执行状态；`/metrics` 应在生产网络中限制访问。

## 三个明确不做

1. 不训练基础大模型。
2. 不执行 INSERT、UPDATE、DELETE、DROP 等写操作。
3. 不让 LLM（大语言模型）作为最终业务数字计算器。

## 安全边界

- 认证负责证明用户是谁。
- RBAC（基于角色的访问控制）负责决定角色能做什么。
- Workspace（工作空间）负责隔离不同租户的数据。
- 客户端提交的 `tenant_id` 不能直接信任，必须由服务端成员关系确定。
- Alembic 迁移和种子脚本使用管理员账号；FastAPI 使用无超级权限的运行时账号。
- PostgreSQL RLS（行级安全策略）根据事务中的 `app.current_workspace_id` 自动过滤业务和目录数据。
- RLS 未设置上下文时默认拒绝读取，不依赖每条应用查询自觉写对过滤条件。
- 应用层 SQL 校验与数据库只读账号同时存在，形成多层防护。
- 独立只读数据库角色只能 `SELECT` 业务表，不能读取身份、目录或审计表，也不能写入。
- 查询事务设置 `statement_timeout` 与 `lock_timeout`，返回行数最多 100。
- SQL 的成功、拒绝和数据库错误都写入带 Workspace RLS 的审计日志。
- API Key（接口密钥）、JWT（登录凭证）签名密钥和数据库密码不能提交到 Git。

## 第一版范围

第一版包括：

- 单一 PostgreSQL 数据源
- 受控 Agent
- FastAPI 后端
- React 管理端
- 测试、评测和 Trace

第一版暂不包括：

- 多 Agent 协作
- MCP Server
- 多种数据库连接器
- Kubernetes 和大规模分布式部署
