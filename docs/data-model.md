# InsightAgent 数据模型

## 目标

数据模型文档说明项目需要保存哪些数据、每个字段表示什么，以及业务数据、元数据和运行数据之间的关系。

## 三类数据

### 业务数据

- `regions`（地区）
- `customers`（客户）
- `orders`（订单），同时保留下单金额和支付金额
- `order_items`（订单明细）
- `refunds`（退款记录）

业务数据必须按租户隔离，核心业务表包含 `tenant_id`（租户编号）或能关联到租户。

### 元数据

- `data_sources`（数据源）
- `catalog_tables`（表目录）
- `catalog_columns`（字段目录）
- `metrics`（指标）

元数据说明每张表、每个字段和每个指标的业务含义。

### 运行数据

- `users`（用户）
- `workspaces`（工作空间）
- `memberships`（成员关系）
- `query_runs`（查询运行记录）
- `agent_steps`（Agent 执行步骤）
- `audit_logs`（审计日志）

运行数据记录谁发起了什么操作、Agent 执行了哪些步骤以及结果如何。

## 核心系统表

### users（用户）

- `id`（编号）
- `email`（邮箱）
- `password_hash`（密码哈希）
- `status`（状态）
- `created_at`（创建时间）

### workspaces（工作空间）

- `id`（编号）
- `name`（名称）
- `slug`（唯一短标识）
- `status`（状态）

### memberships（成员关系）

- `user_id`（用户编号）
- `workspace_id`（工作空间编号）
- `role`（角色）：`owner`（所有者）、`admin`（管理员）、`analyst`（分析师）、`viewer`（只读查看者）
- 同一个用户和同一个工作空间只能存在一条有效成员关系

### data_sources（数据源）

- `id`（编号）
- `workspace_id`（工作空间编号）
- `name`（名称）
- `database_schema`（数据库模式）
- `readonly_role`（只读数据库角色）
- `status`（状态）
- `created_at`（创建时间）

### catalog_tables（表目录）

- `id`（编号）
- `data_source_id`（数据源编号）
- `schema_name`（模式名称）
- `table_name`（表名）
- `description`（业务说明）
- `is_active`（是否启用）
- `created_at`（创建时间）

### catalog_columns（字段目录）

- `id`（编号）
- `table_id`（表目录编号）
- `column_name`（字段名）
- `data_type`（数据类型）
- `description`（业务说明）
- `is_sensitive`（是否敏感）
- `is_active`（是否启用）
- `ordinal_position`（字段顺序）

### metrics（指标）

- `id`（编号）
- `workspace_id`（工作空间编号）
- `code`（指标稳定编码）
- `name`（指标名称）
- `aliases`（别名列表）
- `description`（业务口径）
- `expression`（计算表达式）
- `source_tables`（来源表列表）
- `source_columns`（来源字段列表）
- `unit`（单位）
- `version`（版本）
- `is_active`（是否启用）
- `created_at`（创建时间）

### query_runs（查询运行记录）

- `id`（编号）
- `trace_id`（跨步骤追踪编号）
- `workspace_id`（工作空间编号）
- `user_id`（用户编号）
- `thread_id`（同一澄清对话的会话编号）
- `question`（原始问题）
- `selected_metric_code`（用户确认的指标编码）
- `status`（completed、needs_clarification、no_results 或 failed）
- `answer`（最终回答）
- `final_sql`（最终 SQL）
- `stop_reason`（停止原因）
- `error_code`（稳定错误码）
- `input_tokens`（模型输入 Token 总数）
- `output_tokens`（模型输出 Token 总数）
- `elapsed_ms`（总耗时毫秒）
- `created_at`（创建时间）

### agent_steps（Agent 执行步骤）

- `id`（编号）
- `run_id`（运行记录编号）
- `workspace_id`（工作空间编号，用于 RLS）
- `step_no`（步骤序号）
- `node_name`（LangGraph 节点名称）
- `status`（节点状态）
- `summary`（中文执行摘要）
- `details`（结构化工具结果，不含模型思维链）
- `elapsed_ms`（耗时毫秒）
- `created_at`（创建时间）

### audit_logs（审计日志）

- `id`（编号）
- `workspace_id`（工作空间编号）
- `user_id`（用户编号）
- `action`（操作）
- `resource_type`（资源类型）
- `resource_id`（资源编号）
- `result`（结果：允许或拒绝）
- `details`（脱敏后的 SQL、校验结论和错误码）
- `elapsed_ms`（执行耗时毫秒）
- `created_at`（创建时间）

## 第一版指标口径

| 指标 | 定义 |
|---|---|
| GMV（已支付交易总额） | 统计期内已支付订单的 `paid_amount`（支付金额）总和 |
| 支付订单数 | 统计期内已支付的不同订单数量 |
| 客单价 | 同一统计期 GMV 除以支付订单数 |
| 金额退款率 | 退款金额合计除以已支付金额合计 |
| 下单销售额 | `order_amount`（下单金额）合计，是候选口径 |
| 支付销售额 | `paid_amount`（支付金额）合计，是候选口径 |

“销售额”故意保留两个候选口径，用来测试 Agent 遇到指标歧义时是否会暂停并追问用户。

## 合成数据规则

- 至少生成两个租户的数据
- 至少覆盖六个月订单
- 包含已支付、未支付、部分退款和全额退款
- 使用固定随机种子，保证重复运行结果一致
- 不使用真实姓名、手机号或交易数据
