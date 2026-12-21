# InsightAgent 数据洞察智能体

InsightAgent 是一个面向企业数据分析场景的受控 Agent。

业务用户可以用自然语言提出问题，系统会检索相关的表、字段和指标口径，选择工具，生成并校验 SQL，查询只读数据库，并根据真实查询结果决定继续分析、要求澄清、纠正错误或停止。

## 当前状态

当前完成第一阶段基础骨架，正在推进数据库和 Agent 核心能力。

当前已经完成：

- FastAPI 应用与 `/health`、`/ready` 接口
- `/ready` 在数据库未配置时返回结构化 503
- 4 个接口自动化测试
- 项目架构、数据模型和目录文档
- 6 项指标目录及销售额歧义定义
- 双租户合成电商数据与可重复生成脚本

后续里程碑：

- PostgreSQL 数据库
- LangGraph Agent
- pgvector 混合检索
- React 前端
- Docker 与持续集成部署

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

## 安全边界

1. 模型不直接计算业务数字，数据库负责确定性计算。
2. Agent 只能执行经过校验的只读查询。
3. API Key、数据库密码和 JWT 密钥不进入 Git。
4. 当前为个人独立项目，不声称已有商业部署或真实企业客户。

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
