# InsightAgent 目录说明

## 命名规则

代码目录和 Python 文件使用英文 ASCII 名称，避免中文、空格和括号，减少 import、Docker、CI 和部署环境中的路径兼容问题。本文档负责给每个英文名称提供中文翻译和用途说明。

## 目录结构

```text
insight-agent/                 # InsightAgent 项目根目录
├── backend/                   # 后端：服务器和业务代码
│   ├── app/                   # 应用代码主目录
│   │   ├── api/               # API 接口层
│   │   ├── core/              # 核心配置和通用基础设施
│   │   ├── db/                # 数据库连接、会话和迁移
│   │   ├── models/            # SQLAlchemy 数据模型
│   │   ├── schemas/           # Pydantic 请求和响应结构
│   │   ├── services/          # 业务服务层
│   │   ├── agent/             # LangGraph 智能体状态、节点和路由
│   │   └── tools/             # Agent 可调用的工具
│   └── tests/                 # pytest 测试
├── data/                      # 数据文件
│   ├── demo/                  # 合成演示数据
│   └── catalog/               # 表、字段和指标目录
├── docs/                      # 项目文档
├── scripts/                   # 数据和运维脚本
├── frontend/                  # React 前端
└── evals/                     # Agent 评测题和评测报告
```

## 英文名称与中文用途

| 英文名称 | 中文含义 | 主要用途 |
|---|---|---|
| `insight-agent` | 数据洞察智能体 | 项目根目录 |
| `backend` | 后端 | 服务器、API、数据库和 Agent 代码 |
| `app` | 应用代码 | 后端应用主目录 |
| `api` | 接口 | 登录、提问、运行记录等 HTTP 接口 |
| `core` | 核心配置 | 环境变量、设置、日志和通用能力 |
| `db` | 数据库 | 数据库连接、会话、Alembic 迁移 |
| `models` | 数据模型 | 用户、Workspace、订单、指标等表模型 |
| `schemas` | 数据结构 | API 请求、响应和校验结构 |
| `services` | 业务服务 | 检索目录、校验 SQL、创建查询等业务逻辑 |
| `agent` | 智能体 | LangGraph 状态图、节点、条件分支和停止逻辑 |
| `tools` | 工具 | search_catalog、validate_sql、execute_readonly_sql 等工具 |
| `tests` | 测试 | pytest 自动化测试 |
| `data` | 数据 | 样例数据与业务元数据 |
| `demo` | 演示 | 合成电商业务数据 |
| `catalog` | 数据目录 | 表、字段、指标名称和口径 |
| `docs` | 文档 | 架构、数据模型和目录说明 |
| `scripts` | 脚本 | 生成样例数据、评测和运维脚本 |
| `frontend` | 前端 | React + TypeScript 用户界面 |
| `evals` | 评测 | 测试问题、期望结果和评测报告 |

## 使用规则

1. 不把业务数据提交到 Git，不提交真实 Key、密码和 Token。
2. 某个目录暂时为空是正常的；加入真实代码文件后它会被 Git 跟踪。
3. 以后创建文件名也使用英文和连字符，例如 `data-model.md`、`health.py`、`test_health.py`。
4. 文件名和代码不写中文，文档内容用中文解释用途。
