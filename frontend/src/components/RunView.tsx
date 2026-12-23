import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { buildChartConfig } from "../chart";
import type {
  AgentRunResponse,
  AgentStep,
  RunStatus,
  RunTraceResponse,
} from "../types";

interface RunViewProps {
  run: AgentRunResponse | RunTraceResponse;
  question: string;
  workspaceName: string;
  continuing: boolean;
  onChooseMetric: (code: string) => void;
}

const statusCopy: Record<
  RunStatus,
  { label: string; icon: string; eyebrow: string }
> = {
  completed: {
    label: "分析完成",
    icon: "✓",
    eyebrow: "VERIFIED ANSWER",
  },
  needs_clarification: {
    label: "需要确认口径",
    icon: "?",
    eyebrow: "CLARIFICATION REQUIRED",
  },
  no_results: {
    label: "目录无匹配",
    icon: "∅",
    eyebrow: "NO CATALOG MATCH",
  },
  failed: {
    label: "运行未完成",
    icon: "!",
    eyebrow: "RUN STOPPED",
  },
};

const nodeLabels: Record<string, string> = {
  search_catalog: "目录检索",
  generate_sql: "SQL 生成",
  validate_sql: "SQL 安全校验",
  execute_sql: "只读执行",
  generate_answer: "回答生成",
  clarify: "指标澄清",
  no_results: "无结果停止",
  fail: "安全停止",
  graph: "状态图异常",
};

function stepStatusLabel(status: string): string {
  if (status === "completed" || status === "allowed") {
    return "完成";
  }
  if (status === "rejected") {
    return "已拒绝";
  }
  if (status === "success") {
    return "成功";
  }
  if (status === "error") {
    return "执行失败";
  }
  return status;
}

function displayCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

function stopReasonLabel(reason: string | null): string {
  if (!reason) {
    return "—";
  }
  const labels: Record<string, string> = {
    answer_generated: "根据真实数据生成回答",
    clarification_required: "等待用户确认指标口径",
    no_catalog_matches: "目录中没有相关资产",
    sql_validation_failed: "SQL 安全校验未通过",
    sql_execution_failed: "数据库执行失败",
    token_budget_exhausted: "Token 预算已耗尽",
    step_budget_exhausted: "步骤预算已耗尽",
    repair_budget_exhausted: "SQL 修复次数已耗尽",
    answer_fallback: "回答模型失败，已返回数据库结果",
    empty_result: "数据库返回空结果",
    agent_internal_error: "Agent 内部异常",
  };
  return labels[reason] ?? reason;
}

function TraceTimeline({ steps }: { steps: AgentStep[] }) {
  return (
    <div className="trace-timeline">
      {steps.map((step, index) => {
        const toolCalls = Array.isArray(
          step.details?.tool_calls,
        )
          ? (step.details.tool_calls as Array<{
              tool_name?: string;
              arguments?: unknown;
              result?: unknown;
            }>)
          : [];
        return (
          <article className="trace-step" key={step.step_no}>
            <div className="trace-step__rail">
              <span
                className={`trace-index trace-index--${step.status}`}
              >
                {step.step_no}
              </span>
              {index < steps.length - 1 && (
                <span className="trace-line" />
              )}
            </div>
            <div className="trace-step__body">
              <div className="trace-step__heading">
                <div>
                  <strong>
                    {nodeLabels[step.node_name] ?? step.node_name}
                  </strong>
                  <code>{step.node_name}</code>
                </div>
                <div className="trace-step__meta">
                  <span
                    className={`mini-status mini-status--${step.status}`}
                  >
                    {stepStatusLabel(step.status)}
                  </span>
                  <span>{step.elapsed_ms} ms</span>
                </div>
              </div>
              <p>{step.summary}</p>
              {toolCalls.length > 0 && (
                <div className="tool-chip-row">
                  {toolCalls.map((tool, toolIndex) => (
                    <span
                      className="tool-chip"
                      key={`${step.step_no}-${toolIndex}`}
                    >
                      <span>TOOL</span>
                      {tool.tool_name}
                    </span>
                  ))}
                </div>
              )}
              <details className="trace-details">
                <summary>查看结构化工具结果</summary>
                <pre>
                  {JSON.stringify(step.details, null, 2)}
                </pre>
              </details>
            </div>
          </article>
        );
      })}
    </div>
  );
}

export function RunView({
  run,
  question,
  workspaceName,
  continuing,
  onChooseMetric,
}: RunViewProps) {
  const isLiveRun = "rows" in run;
  const rows = isLiveRun ? run.rows : [];
  const columns = isLiveRun ? run.columns : [];
  const sql = isLiveRun ? run.sql : run.final_sql;
  const catalog = isLiveRun
    ? run.catalog_context
    : { metrics: [], tables: [] };
  const clarificationOptions =
    isLiveRun && "clarification_options" in run
      ? run.clarification_options
      : [];
  const clarificationQuestion =
    isLiveRun && "clarification_question" in run
      ? run.clarification_question
      : null;
  const [chartType, setChartType] = useState<"bar" | "line">("bar");
  const [copied, setCopied] = useState(false);
  const chart = useMemo(
    () => buildChartConfig(rows, columns),
    [rows, columns],
  );
  const status = statusCopy[run.status];

  async function copySql() {
    if (!sql) {
      return;
    }
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <section className="run-view">
      <div className="run-header card">
        <div className={`run-status-mark run-status-mark--${run.status}`}>
          {status.icon}
        </div>
        <div className="run-header__copy">
          <span className="eyebrow">{status.eyebrow}</span>
          <div className="run-title-line">
            <h2>{status.label}</h2>
            <span className={`status-badge status-badge--${run.status}`}>
              {status.label}
            </span>
          </div>
          <p>{question}</p>
        </div>
        <div className="run-header__metrics">
          <div>
            <span>Workspace</span>
            <strong>{workspaceName}</strong>
          </div>
          <div>
            <span>总耗时</span>
            <strong>{run.elapsed_ms} ms</strong>
          </div>
          <div>
            <span>Token</span>
            <strong>{run.input_tokens + run.output_tokens}</strong>
          </div>
        </div>
      </div>

      {run.status === "needs_clarification" &&
        clarificationOptions.length > 0 && (
          <div className="card clarification-card">
            <div className="card-kicker">
              <span className="status-dot status-dot--amber" />
              指标口径冲突
            </div>
            <h3>
              {clarificationQuestion ??
                "请选择本次查询使用的业务口径"}
            </h3>
            <p className="muted">
              Agent 已暂停，没有生成或执行 SQL。不同口径会得到不同业务结论。
            </p>
            <div className="clarification-grid">
              {clarificationOptions.map((option, index) => (
                <button
                  key={option.code}
                  className="clarification-option"
                  disabled={continuing}
                  type="button"
                  onClick={() => onChooseMetric(option.code)}
                >
                  <span className="option-index">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <span className="option-copy">
                    <strong>{option.name}</strong>
                    <code>{option.code}</code>
                    <span>{option.description}</span>
                  </span>
                  <span className="option-arrow">→</span>
                </button>
              ))}
            </div>
          </div>
        )}

      {run.status === "completed" && run.answer && (
        <article className="card answer-card">
          <div className="card-kicker">
            <span className="status-dot status-dot--green" />
            DATABASE-GROUNDED ANSWER
          </div>
          <blockquote>{run.answer}</blockquote>
          <div className="answer-footnote">
            <span>✓</span>
            回答中的业务数字来自本次只读 SQL 查询结果
          </div>
        </article>
      )}

      {(run.status === "failed" ||
        run.status === "no_results") && (
        <article className="card stop-card">
          <div className="card-kicker">
            <span className="status-dot status-dot--red" />
            安全停止
          </div>
          <h3>{stopReasonLabel(run.stop_reason)}</h3>
          <p>
            {("message" in run && run.message) ||
              (run.status === "no_results"
                ? "当前目录中没有与该问题匹配的指标、表或字段，因此没有生成 SQL。"
                : "本次运行没有生成可验证答案，请查看下方执行轨迹。")}
          </p>
          {run.error_code && (
            <code className="error-code">{run.error_code}</code>
          )}
        </article>
      )}

      {isLiveRun && rows.length > 0 && (
        <div className="result-grid">
          <article className="card table-card">
            <div className="section-heading">
              <div>
                <span className="eyebrow">QUERY RESULT</span>
                <h3>查询结果</h3>
              </div>
              <span className="count-badge">{rows.length} 行</span>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    {(columns.length > 0
                      ? columns
                      : Object.keys(rows[0] ?? {})
                    ).map((column) => (
                      <th key={column}>{column}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, rowIndex) => (
                    <tr key={rowIndex}>
                      {(columns.length > 0
                        ? columns
                        : Object.keys(row)
                      ).map((column) => (
                        <td key={column}>
                          {displayCell(row[column])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>

          <article className="card chart-card">
            <div className="section-heading">
              <div>
                <span className="eyebrow">VISUALIZATION</span>
                <h3>结果图表</h3>
              </div>
              {chart && (
                <div className="segmented-control">
                  <button
                    className={
                      chartType === "bar" ? "is-active" : ""
                    }
                    type="button"
                    onClick={() => setChartType("bar")}
                  >
                    柱状
                  </button>
                  <button
                    className={
                      chartType === "line" ? "is-active" : ""
                    }
                    type="button"
                    onClick={() => setChartType("line")}
                  >
                    折线
                  </button>
                </div>
              )}
            </div>
            {!chart && (
              <div className="chart-empty">
                当前结果没有可绘制的数值列。
              </div>
            )}
            {chart && chartType === "bar" && (
              <div className="chart-wrap">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={chart.data}
                    margin={{
                      top: 8,
                      right: 12,
                      left: 0,
                      bottom: 4,
                    }}
                  >
                    <CartesianGrid
                      strokeDasharray="4 4"
                      vertical={false}
                      stroke="#dfe6f0"
                    />
                    <XAxis
                      dataKey={chart.xKey}
                      tickLine={false}
                      axisLine={false}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      width={72}
                    />
                    <Tooltip
                      cursor={{ fill: "rgba(37, 99, 235, 0.06)" }}
                    />
                    {chart.series.length > 1 && <Legend />}
                    {chart.series.map((series, index) => (
                      <Bar
                        key={series}
                        dataKey={series}
                        fill={
                          ["#2563eb", "#14b8a6", "#f59e0b"][
                            index % 3
                          ]
                        }
                        radius={[7, 7, 0, 0]}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
            {chart && chartType === "line" && (
              <div className="chart-wrap">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={chart.data}
                    margin={{
                      top: 8,
                      right: 12,
                      left: 0,
                      bottom: 4,
                    }}
                  >
                    <CartesianGrid
                      strokeDasharray="4 4"
                      vertical={false}
                      stroke="#dfe6f0"
                    />
                    <XAxis
                      dataKey={chart.xKey}
                      tickLine={false}
                      axisLine={false}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      width={72}
                    />
                    <Tooltip />
                    {chart.series.length > 1 && <Legend />}
                    {chart.series.map((series, index) => (
                      <Line
                        key={series}
                        dataKey={series}
                        type="monotone"
                        stroke={
                          ["#2563eb", "#14b8a6", "#f59e0b"][
                            index % 3
                          ]
                        }
                        strokeWidth={3}
                        dot={{ r: 4 }}
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </article>
        </div>
      )}

      {sql && (
        <article className="card sql-card">
          <div className="section-heading">
            <div>
              <span className="eyebrow">AUDITABLE SQL</span>
              <h3>执行 SQL</h3>
            </div>
            <button
              className="button button--ghost button--small"
              type="button"
              onClick={copySql}
            >
              {copied ? "已复制" : "复制 SQL"}
            </button>
          </div>
          <pre className="sql-code">
            <code>{sql}</code>
          </pre>
        </article>
      )}

      {catalog.metrics.length > 0 && (
        <article className="card evidence-card">
          <div className="section-heading">
            <div>
              <span className="eyebrow">METRIC EVIDENCE</span>
              <h3>使用的指标口径</h3>
            </div>
            <span className="count-badge">
              {catalog.metrics.length} 个指标
            </span>
          </div>
          <div className="metric-grid">
            {catalog.metrics.map((metric) => (
              <div className="metric-card" key={metric.code}>
                <div className="metric-card__top">
                  <span>
                    {metric.name}
                  </span>
                  <code>{metric.code}</code>
                </div>
                <p>{metric.description}</p>
                <div className="metric-expression">
                  <span>计算口径</span>
                  <code>{metric.expression}</code>
                </div>
                <div className="metric-sources">
                  <span>来源表</span>
                  {metric.source_tables.map((table) => (
                    <code key={table}>{table}</code>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </article>
      )}

      <article className="card trace-card">
        <div className="section-heading trace-heading">
          <div>
            <span className="eyebrow">AGENT TRACE</span>
            <h3>执行轨迹</h3>
          </div>
          <div className="trace-identifiers">
            <span title={run.trace_id}>
              trace <code>{run.trace_id.slice(0, 8)}</code>
            </span>
            <span title={run.thread_id}>
              thread <code>{run.thread_id.slice(0, 8)}</code>
            </span>
            <span>
              tokens{" "}
              <code>
                {run.input_tokens} / {run.output_tokens}
              </code>
            </span>
          </div>
        </div>
        <TraceTimeline steps={run.steps} />
      </article>
    </section>
  );
}

export default RunView;
