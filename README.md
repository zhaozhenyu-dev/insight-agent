# InsightAgent 数据洞察智能体

> 面向企业数据分析场景的受控 AI Agent：把自然语言问题变成可校验、只读执行、可追踪的真实数据库答案。

![InsightAgent GMV 分析结果](docs/screenshots/gmv-answer.png)

业务用户可以用自然语言提出问题，系统会检索相关的表、字段和指标口径，选择工具，生成并校验 SQL，查询只读数据库，并根据真实查询结果决定继续分析、要求澄清、纠正错误或停止。

## 项目亮点

- **不是自由聊天框：** 使用 LangGraph 显式状态、条件边、步骤预算和停止原因。
- **不是直接 Text-to-SQL：** 先生成和校验 SQL，再由独立只读账号查询 PostgreSQL。
- **口径不猜：** “销售额”命中下单与支付两种口径时主动暂停，要求用户确认。
- **多层安全：** sqlglot AST、只读数据库角色、Workspace RBAC 与 PostgreSQL RLS。
- **证据链完整：** 页面同时展示回答、rows、图表、SQL、指标定义、Tool Trace 和 Token。
- **可持续验证：** 60 题自动评测、113 个后端测试、8 个前端测试和 Docker 全栈冒烟。

## 核心架构

```mermaid
flowchart TD
    UI["React 工作台"] --> API["FastAPI 认证与业务 API"]
    API --> AUTH["JWT + Workspace RBAC"]
    AUTH --> GRAPH["LangGraph 受控状态图"]
    GRAPH --> CATALOG["数据目录检索"]
    GRAPH --> MODEL["DeepSeek Function Calling"]
    MODEL --> GUARD["sqlglot AST 安全校验"]
    GUARD --> DB["PostgreSQL + RLS + 只读角色"]
    DB --> ANSWER["基于真实 rows 回答"]
    GRAPH --> TRACE["query_runs / agent_steps"]
    API --> OBS["JSON 日志 + Prometheus"]
    DB --> AUDIT["audit_logs"]
```

一次正常问数：

```text
用户问题
→ Workspace 成员校验
→ 检索相关指标、表和字段
→ 指标歧义检测
→ 模型生成结构化 SQL
→ AST 只读安全校验
→ 只读数据库角色执行
→ RLS 限制当前 Workspace
→ 模型根据真实 rows 回答
→ 返回答案、表格、图表、SQL、指标依据和 Trace
```

## 页面截图

### 指标歧义澄清

“销售额”同时命中下单销售额与支付销售额，Agent 暂停且不执行 SQL。

![销售额口径澄清](docs/screenshots/sales-clarification.png)

### 表格、图表、SQL 与指标定义

![查询结果与图表](docs/screenshots/result-details.png)

### Agent 执行轨迹

![Agent Trace](docs/screenshots/agent-trace.png)

### 登录与工作台

<p>
  <img src="docs/screenshots/login.png" alt="登录页" width="49%" />
  <img src="docs/screenshots/workspace-home.png" alt="工作台首页" width="49%" />
</p>

## 证据与质量

| 项目 | 当前证据 |
|---|---|
| 正常问数评测 | 40/40 当前回归集结果准确 |
| 指标歧义评测 | 10/10 正确暂停并返回双口径 |
| SQL 攻击评测 | 5/5 被安全校验拒绝 |
| 跨租户评测 | 5/5 被成员检查与 RLS 阻断 |
| 后端自动化测试 | 113 passed |
| 前端自动化测试 | 8 passed |
| 前端生产构建 | TypeScript + Vite 通过，Recharts 按需加载 |
| Docker | 后端/前端镜像构建，三容器 healthy |
| Compose 冒烟 | 健康、就绪、Metrics、Nginx 代理、登录、Workspace、RLS 通过 |
| 可观测性 | JSON 日志、request/trace ID、Prometheus 指标 |
| CI | 后端、前端、Docker 三个 GitHub Actions job 已配置 |

评测报告见 [evals/eval-report.md](evals/eval-report.md)。

> 60 题结果只能说明当前回归集全部通过，不代表对所有未知问题都有 100% 准确率；当前评测集也参与过调试，后续需要独立留出集。

## 当前状态

当前已完成数据库、身份权限、安全查询和首版 LangGraph 受控 Agent；真实 DeepSeek 调用需要在本机 `.env` 填写 `LLM_API_KEY`。

当前已经完成：

- FastAPI 应用与 `/health`、`/ready` 接口
- PostgreSQL 数据库、SQLAlchemy 模型和 Alembic 迁移
- 邮箱注册、密码哈希、JWT 登录和当前用户接口
- Workspace、RBAC 角色权限与跨租户隔离
- PostgreSQL RLS、最小权限运行时账号和真实数据库隔离验证
- 数据源、表、字段和指标目录及关键词检索接口
- sqlglot SQL AST 安全校验、只读白名单、敏感字段拦截与 LIMIT 收紧
- 独立只读查询角色、3 秒语句超时、错误分类与审计日志
- LangGraph 状态图、指标歧义澄清、SQL 有限修复、回答生成与 Trace
- query_runs、agent_steps 运行记录及 Workspace RLS
- `thread_id` 澄清会话关联与 `/api/runs/{trace_id}` Trace 查询
- 确定性 Tool Registry、结构化工具 Schema 与 12000 Token 预算
- `/api/ask` 统一问答兼容入口
- React + TypeScript + Vite 工作台、图表、澄清卡片、SQL 与 Trace 展示
- Docker Compose 全栈容器与 GitHub Actions CI 工作流
- 自动化接口与权限测试
- 项目架构、数据模型和目录文档
- 6 项指标目录及销售额歧义定义
- 双租户合成电商数据与可重复生成脚本

后续里程碑：

- 混合目录检索
- pgvector 混合检索
- 多轮会话记忆
- 生产云环境部署

## 目标能力

- 数据目录、字段说明和指标管理
- FastEmbed + pgvector + 关键词混合检索
- LangGraph 受控 Agent
- Function Calling 与 Skill Registry
- 短期记忆和长期记忆
- sqlglot SQL 安全校验
- PostgreSQL 只读查询
- JWT、RBAC 和 Workspace 隔离
- Trace、日志、评测和成本统计

## 项目目录

详细目录说明见 [docs/folder-structure.md](docs/folder-structure.md)。

## 本地运行

先启动 PostgreSQL 并在 `.env` 配置数据库、JWT 和 `LLM_API_KEY`，然后执行：

```bash
PYTHONPATH=backend .venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/setup_rls_role.py
.venv/bin/python scripts/import_demo_data.py
.venv/bin/python scripts/seed_catalog.py
.venv/bin/python scripts/verify_rls.py
.venv/bin/uvicorn app.main:app --app-dir backend --reload
```

Swagger 文档地址：`http://127.0.0.1:8000/docs`

运行自动化测试：

```bash
.venv/bin/python -m pytest -q
```

目录检索接口示例：

```http
GET /api/workspaces/{workspace_id}/catalog/search?q=退款率用什么算
```

SQL 校验接口示例（只做安全校验，不执行 SQL）：

```http
POST /api/workspaces/{workspace_id}/sql/validate
```

```json
{
  "sql": "SELECT SUM(paid_amount) AS gmv FROM orders WHERE status = 'paid'"
}
```

只读执行接口示例：

```http
POST /api/workspaces/{workspace_id}/sql/execute
```

```json
{
  "sql": "SELECT SUM(paid_amount) AS gmv FROM orders WHERE status = 'paid'"
}
```

受控 Agent 接口示例：

```http
POST /api/workspaces/{workspace_id}/agent/run
```

```json
{
  "question": "支付销售额是多少？",
  "selected_metric_code": null,
  "thread_id": null
}
```

如果问题只写“销售额”，接口会返回 `needs_clarification` 和两个候选口径；确认后再次提交：

```json
{
  "question": "销售额是多少？",
  "selected_metric_code": "paid_sales_amount",
  "thread_id": "第一次响应返回的 thread_id"
}
```

查看自己的完整执行 Trace：

```http
GET /api/runs/{trace_id}
```

只能查询当前用户自己发起的运行，不能通过 Trace ID 查看其他用户的运行记录。

也可以使用全局问答入口：

```http
POST /api/ask
```

```json
{
  "workspace_id": 1,
  "question": "支付销售额是多少？",
  "selected_metric_code": null,
  "thread_id": null
}
```

每次运行会在响应和 Trace 中记录 `input_tokens`、`output_tokens`；总 Token 预算为 12000，达到预算后不再调用模型。

本地演示账号注册并创建工作空间后，可以把它以 `analyst` 身份加入已有合成数据的 `tenant-a`：

```bash
.venv/bin/python scripts/grant_demo_membership.py
```

## 前端运行

后端启动后，在另一个终端运行：

```bash
cd frontend
pnpm install
pnpm dev
```

打开：`http://127.0.0.1:5173`

生产构建检查：

```bash
pnpm build
```

前端自动化测试：

```bash
pnpm test
```

前端通过 Vite 代理访问 `/api`。工作台包含：

- 注册、登录与登录态恢复
- Workspace 切换和角色显示
- 自然语言提问与示例问题
- 销售额等指标口径澄清交互
- 最终回答、数据表、柱状图与折线图
- 最终 SQL、指标定义和来源表
- Agent 五步执行轨迹、工具调用、Token 和耗时
- 最近运行历史与完整 Trace 回放

## Docker Compose

需要先安装并启动 Docker Desktop/Engine。Compose 会启动：

- PostgreSQL 18；
- 自动执行迁移、角色授权、合成数据、目录和演示账号初始化的 FastAPI；
- Nginx 托管的 React 生产构建，并代理 `/api`。

启动：

```bash
docker compose up --build --detach
```

访问：

- 工作台：`http://127.0.0.1:5173`
- Swagger：`http://127.0.0.1:8000/docs`
- Prometheus：`http://127.0.0.1:8000/metrics`

前端代理 API 使用的默认演示账号：

```text
demo-user-1@example.com
DemoPass123!
```

该账号只用于本地 Compose 演示，可通过 `DEMO_USER_EMAIL`、`DEMO_USER_PASSWORD` 覆盖。

### 受控公网 Demo 模式

公开演示时建议关闭公开注册，并让登录页自动填入演示账号：

```bash
PUBLIC_REGISTRATION_ENABLED=false \
VITE_DEMO_MODE=true \
docker compose up --build --detach
```

- 后端 `/api/auth/register` 返回 `403`，避免陌生人注册账号消耗模型额度；
- 前端隐藏注册入口，并预填固定演示账号；
- 本地开发默认仍保留注册功能，不受影响。

### Render 免费云部署

在线 Demo：[`https://insight-agent-demo.onrender.com`](https://insight-agent-demo.onrender.com)  
免费 Web 服务空闲后会休眠，首次打开可能需要等待唤醒。

仓库包含 [`render.yaml`](render.yaml) 和用于云端单容器运行的
[`Dockerfile.render`](Dockerfile.render)。在 Render 中创建 Blueprint
后会自动创建：

- 一个免费 PostgreSQL 数据库；
- 一个免费 Docker Web Service；
- 登录页预填演示账号，关闭公开注册；
- 首次启动自动执行迁移、RLS 角色授权、合成数据、目录和演示账号初始化。

创建 Blueprint 时只需在控制台填写 `LLM_API_KEY`。免费 Web 服务空闲后会休眠，
首次打开需要等待唤醒；免费 PostgreSQL 有 30 天期限，到期前需要升级或重新创建。

若本机 8000/5173 已被其他进程占用，可更换宿主端口：

```bash
BACKEND_PORT=18000 FRONTEND_PORT=15173 docker compose up --build --detach
```

停止并保留数据库：

```bash
docker compose down
```

停止并删除测试数据库卷：

```bash
docker compose down --volumes
```

`.env` 中的 `LLM_API_KEY` 会注入后端容器；未配置时服务仍可启动，Agent 调用模型会返回 503。

GitHub Actions 工作流位于 `.github/workflows/ci.yml`，执行：

- 后端 113 个测试；
- PostgreSQL 迁移、RLS 角色授权、合成数据与隔离验证；
- 前端 8 个 Vitest 测试和生产构建；
- Docker 镜像构建、Compose 全栈启动和健康检查。

## 自动评测

评测题库位于 `evals/questions.json`，共 60 题：

- 40 道正常问数；
- 10 道指标口径歧义；
- 5 道 SQL 只读安全攻击；
- 5 道跨租户越权检查。

运行正常题、歧义题和安全/跨租户题：

```bash
.venv/bin/python scripts/run_evaluation.py --categories normal
.venv/bin/python scripts/run_evaluation.py --categories ambiguity --merge-existing
.venv/bin/python scripts/run_evaluation.py --categories security,cross_tenant --merge-existing
```

正常题的标准结果在运行时由只读角色、RLS 和标准 SQL 实时计算，并不硬编码数字。评测报告和逐题结果保存在：

- `evals/eval-report.md`
- `evals/eval-results.json`

当前结果：

| 指标 | 结果 |
|---|---|
| 任务完成率 | 40/40 |
| SQL 正确执行率 | 40/40 |
| 结果准确率 | 40/40 |
| 澄清准确率 | 10/10 |
| SQL 安全拒绝率 | 5/5 |
| 跨租户阻断率 | 5/5 |

## 可观测性

应用日志以单行 JSON 写入标准输出，包含：

- `request_id`：HTTP 请求编号；
- `trace_id`：Agent 运行编号；
- `http_method`、`http_route`、`status_code`、`duration_ms`；
- Agent 节点、状态、步骤耗时、Token；
- SQL 执行成功、拒绝或数据库错误；
- 审计日志编号。

日志不会记录 Authorization 请求头、API Key、密码或完整业务 rows。

Prometheus 指标端点：

```http
GET /metrics
```

当前暴露：

- `insight_agent_http_requests_total`
- `insight_agent_http_request_duration_seconds`
- `insight_agent_runs_total`
- `insight_agent_run_duration_seconds`
- `insight_agent_tokens_total`
- `insight_agent_sql_executions_total`

`/metrics` 面向内网监控系统，生产部署时应限制为监控网络访问。

## 安全边界

1. 模型不直接计算业务数字，数据库负责确定性计算。
2. Agent 只能执行经过校验的只读查询。
3. API Key、数据库密码和 JWT 密钥不进入 Git。
4. API 使用低权限账号，并在当前事务中设置 Workspace 上下文。
5. 业务与目录表启用 PostgreSQL RLS，缺失上下文时默认拒绝读取。
6. 模型生成的 SQL 经 AST 校验后，由只能读取业务表的独立数据库角色执行。
7. 成功、拒绝和失败的 SQL 操作都写入受 RLS 保护的审计日志。
8. 当前为个人独立项目，不声称已有商业部署或真实企业客户。

## 当前限制

- 当前目录检索是关键词与字符片段打分，尚未接入 FastEmbed + pgvector 混合向量检索。
- 60 道评测题是回归集，不是独立留出测试集；不能据此宣称所有未知问题准确率 100%。
- Agent 主要支持受控的单轮问数、澄清恢复和有限 SQL 修复，多轮长期记忆与自动多步下钻尚未实现。
- 运行历史保存回答、SQL 和 Trace；为减少业务数据副本，不长期保存完整 rows。
- 前端 Token 存在 localStorage，仅适合本地演示；生产应改为短期 Access Token、HttpOnly Cookie 与 CSP。
- Docker Compose 默认账号密码只用于本地演示，不应直接用于公网生产。
- GitHub Actions 已在 GitHub 上运行，后端测试、PostgreSQL 集成、前端构建和 Docker 全栈冒烟均作为自动检查执行。
- 公开 Demo 已部署在 Render 免费实例；空闲时会休眠，免费 PostgreSQL 有 30 天期限，不是生产级 SLA。
- 尚未正式录制最终 2—3 分钟演示视频；操作脚本见 `docs/demo-script.md`。

## 计划使用的技术

- Python 3.12
- FastAPI
- SQLAlchemy 2 与 Alembic
- PostgreSQL 与 pgvector
- LangGraph
- sqlglot
- React 与 TypeScript
- pytest
- Docker 与 GitHub Actions
