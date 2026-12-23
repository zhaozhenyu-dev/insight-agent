import {
  FormEvent,
  Suspense,
  lazy,
  useEffect,
  useMemo,
  useState,
} from "react";
import {
  ApiError,
  createWorkspace,
  getRunTrace,
  getWorkspaces,
  listRuns,
  runAgent,
} from "./api";
import { LoginPage } from "./components/LoginPage";
import { Sidebar } from "./components/Sidebar";
import type {
  AgentRunResponse,
  RunHistoryItem,
  RunTraceResponse,
  Workspace,
} from "./types";

const TOKEN_KEY = "insight_agent_token";
const EMAIL_KEY = "insight_agent_email";
const WORKSPACE_KEY = "insight_agent_workspace";
const RunView = lazy(() => import("./components/RunView"));

const suggestions = [
  {
    label: "GMV",
    question: "已支付订单的 GMV 是多少？",
  },
  {
    label: "歧义演示",
    question: "销售额是多少？",
  },
  {
    label: "退款口径",
    question: "金额退款率是怎么定义的？",
  },
];

function App() {
  const [token, setToken] = useState<string | null>(
    () => localStorage.getItem(TOKEN_KEY),
  );
  const [email, setEmail] = useState(
    () => localStorage.getItem(EMAIL_KEY) ?? "",
  );

  function handleAuthenticated(
    nextToken: string,
    nextEmail: string,
  ) {
    localStorage.setItem(TOKEN_KEY, nextToken);
    localStorage.setItem(EMAIL_KEY, nextEmail);
    setToken(nextToken);
    setEmail(nextEmail);
  }

  function logout() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(EMAIL_KEY);
    localStorage.removeItem(WORKSPACE_KEY);
    setToken(null);
    setEmail("");
  }

  if (!token) {
    return <LoginPage onAuthenticated={handleAuthenticated} />;
  }

  return (
    <WorkspaceApp
      token={token}
      email={email}
      onLogout={logout}
    />
  );
}

interface WorkspaceAppProps {
  token: string;
  email: string;
  onLogout: () => void;
}

function WorkspaceApp({
  token,
  email,
  onLogout,
}: WorkspaceAppProps) {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState<number | null>(
    null,
  );
  const [allHistory, setAllHistory] = useState<RunHistoryItem[]>(
    [],
  );
  const [historyLoading, setHistoryLoading] = useState(true);
  const [booting, setBooting] = useState(true);
  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [activeQuestion, setActiveQuestion] = useState("");
  const [threadId, setThreadId] = useState<string | null>(
    null,
  );
  const [activeRun, setActiveRun] = useState<
    AgentRunResponse | RunTraceResponse | null
  >(null);
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      setBooting(true);
      try {
        const [loadedWorkspaces, loadedRuns] =
          await Promise.all([
            getWorkspaces(token),
            listRuns(token, 50),
          ]);
        if (!active) {
          return;
        }
        setWorkspaces(loadedWorkspaces);
        setAllHistory(loadedRuns);

        const stored = Number(
          localStorage.getItem(WORKSPACE_KEY),
        );
        const initial =
          loadedWorkspaces.find((item) => item.id === stored) ??
          loadedWorkspaces[0];
        if (initial) {
          setWorkspaceId(initial.id);
          localStorage.setItem(
            WORKSPACE_KEY,
            String(initial.id),
          );
        }
      } catch (caught) {
        if (!active) {
          return;
        }
        if (caught instanceof ApiError && caught.status === 401) {
          onLogout();
          return;
        }
        setError(
          caught instanceof ApiError
            ? caught.detail
            : "加载工作空间失败。",
        );
      } finally {
        if (active) {
          setBooting(false);
          setHistoryLoading(false);
        }
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, [onLogout, token]);

  const currentWorkspace = useMemo(
    () =>
      workspaces.find((item) => item.id === workspaceId) ??
      null,
    [workspaceId, workspaces],
  );
  const workspaceHistory = useMemo(
    () =>
      allHistory.filter(
        (item) => item.workspace_id === workspaceId,
      ),
    [allHistory, workspaceId],
  );

  async function refreshHistory() {
    try {
      const loaded = await listRuns(token, 50);
      setAllHistory(loaded);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        onLogout();
      }
    }
  }

  function handleWorkspaceChange(nextId: number) {
    setWorkspaceId(nextId);
    localStorage.setItem(WORKSPACE_KEY, String(nextId));
    setActiveRun(null);
    setActiveQuestion("");
    setQuestion("");
    setThreadId(null);
    setError(null);
  }

  function startNewQuestion() {
    setActiveRun(null);
    setActiveQuestion("");
    setQuestion("");
    setThreadId(null);
    setError(null);
  }

  async function executeQuestion(
    nextQuestion: string,
    selectedMetricCode: string | null,
    nextThreadId: string | null,
  ) {
    if (!workspaceId) {
      return;
    }
    const trimmed = nextQuestion.trim();
    if (!trimmed) {
      setError("请输入要分析的问题。");
      return;
    }
    setLoading(true);
    setError(null);
    setActiveRun(null);
    setActiveQuestion(trimmed);
    try {
      const result = await runAgent(token, workspaceId, {
        question: trimmed,
        selected_metric_code: selectedMetricCode,
        thread_id: nextThreadId,
      });
      setActiveRun(result);
      setQuestion(trimmed);
      if (result.status === "needs_clarification") {
        setThreadId(result.thread_id);
      } else {
        setThreadId(null);
      }
      await refreshHistory();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        onLogout();
        return;
      }
      if (caught instanceof ApiError && caught.status === 403) {
        setError("当前角色没有运行分析的权限，viewer 只能查看。");
      } else if (caught instanceof ApiError && caught.status === 503) {
        setError(
          "模型服务尚未就绪：请确认本地 .env 已配置 LLM_API_KEY，并重启后端。",
        );
      } else {
        setError(
          caught instanceof Error
            ? caught.message
            : "Agent 运行失败。",
        );
      }
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void executeQuestion(question, null, null);
  }

  function chooseClarification(code: string) {
    void executeQuestion(
      activeQuestion,
      code,
      threadId ??
        (activeRun && "thread_id" in activeRun
          ? activeRun.thread_id
          : null),
    );
  }

  async function openHistory(item: RunHistoryItem) {
    setDetailLoading(true);
    setError(null);
    try {
      const trace = await getRunTrace(token, item.trace_id);
      setActiveRun(trace);
      setActiveQuestion(trace.question);
      setQuestion(trace.question);
      setThreadId(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        onLogout();
        return;
      }
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "加载运行记录失败。",
      );
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleCreateWorkspace(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    const slug = String(form.get("slug") ?? "").trim();
    if (!name || !slug) {
      return;
    }
    setCreatingWorkspace(true);
    setError(null);
    try {
      const created = await createWorkspace(token, name, slug);
      const loaded = await getWorkspaces(token);
      setWorkspaces(loaded);
      setWorkspaceId(created.id);
      localStorage.setItem(WORKSPACE_KEY, String(created.id));
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "创建工作空间失败。",
      );
    } finally {
      setCreatingWorkspace(false);
    }
  }

  if (booting) {
    return (
      <div className="app-loading">
        <div className="loading-logo">
          <span>IA</span>
        </div>
        <p>正在载入工作空间与运行记录…</p>
      </div>
    );
  }

  if (workspaces.length === 0) {
    return (
      <main className="onboarding-page">
        <div className="onboarding-card card">
          <div className="brand">
            <span className="brand-mark">IA</span>
            <span>InsightAgent</span>
          </div>
          <span className="eyebrow">FIRST WORKSPACE</span>
          <h1>创建你的第一个工作空间</h1>
          <p className="muted">
            工作空间用于隔离企业的数据、目录、成员和分析记录。
          </p>
          <form
            className="form-stack"
            onSubmit={handleCreateWorkspace}
          >
            <label className="field">
              <span>工作空间名称</span>
              <input
                name="name"
                placeholder="例如：我的演示公司"
                required
              />
            </label>
            <label className="field">
              <span>唯一标识 slug</span>
              <input
                name="slug"
                placeholder="demo-company"
                pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
                required
              />
              <small>只能使用小写字母、数字和连字符</small>
            </label>
            {error && (
              <div className="inline-alert inline-alert--danger">
                {error}
              </div>
            )}
            <button
              className="button button--primary"
              disabled={creatingWorkspace}
              type="submit"
            >
              {creatingWorkspace ? "创建中…" : "创建并进入"}
            </button>
          </form>
          <button
            className="text-switch"
            type="button"
            onClick={onLogout}
          >
            返回登录
          </button>
        </div>
      </main>
    );
  }

  const activeTraceId = activeRun?.trace_id ?? null;
  const clarifying =
    activeRun?.status === "needs_clarification";

  return (
    <div className="app-shell">
      <Sidebar
        email={email}
        workspaces={workspaces}
        workspaceId={workspaceId}
        history={workspaceHistory}
        activeTraceId={activeTraceId}
        historyLoading={historyLoading}
        onWorkspaceChange={handleWorkspaceChange}
        onNewQuestion={startNewQuestion}
        onOpenHistory={openHistory}
        onLogout={onLogout}
      />

      <main className="main-workspace">
        <header className="topbar">
          <div>
            <span className="eyebrow">CONTROLLED ANALYTICS</span>
            <h1>数据洞察工作台</h1>
          </div>
          <div className="topbar-status">
            <span className="status-dot status-dot--green" />
            <span>后端已连接</span>
            <span className="divider" />
            <span>DeepSeek · Function Calling</span>
          </div>
        </header>

        <section
          className={`composer ${
            activeRun || loading ? "composer--compact" : ""
          }`}
        >
          {!activeRun && !loading && (
            <div className="composer-hero">
              <span className="eyebrow">ASK YOUR DATA</span>
              <h2>
                用自然语言提问，
                <br />
                得到可审计的真实答案。
              </h2>
              <p>
                当前工作空间：<strong>{currentWorkspace?.name}</strong>
                。系统会自动检索目录、校验 SQL，并把回答依据完整展示出来。
              </p>
            </div>
          )}

          <form className="question-form" onSubmit={handleSubmit}>
            <div className="question-input-wrap">
              <span className="question-spark">✦</span>
              <textarea
                rows={activeRun ? 2 : 3}
                value={question}
                onChange={(event) =>
                  setQuestion(event.target.value)
                }
                placeholder="例如：已支付订单的 GMV 是多少？"
                disabled={clarifying || loading}
              />
              <button
                className="send-button"
                disabled={
                  loading || clarifying || !question.trim()
                }
                type="submit"
              >
                {loading ? "分析中…" : "开始分析"}
                <span>→</span>
              </button>
            </div>
          </form>

          {!activeRun && !loading && (
            <div className="suggestion-row">
              <span>试试这些问题</span>
              {suggestions.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => setQuestion(item.question)}
                >
                  <small>{item.label}</small>
                  {item.question}
                </button>
              ))}
            </div>
          )}
        </section>

        {error && (
          <div className="global-alert">
            <span className="global-alert__icon">!</span>
            <div>
              <strong>操作未完成</strong>
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={() => setError(null)}
            >
              ×
            </button>
          </div>
        )}

        {(loading || detailLoading) && (
          <section className="card thinking-card">
            <div className="thinking-orbit">
              <span />
              <span />
              <span />
            </div>
            <div>
              <span className="eyebrow">AGENT WORKING</span>
              <h3>正在检索目录并验证查询…</h3>
              <p>
                模型生成的 SQL 必须经过安全校验，并由只读账号执行。
              </p>
            </div>
          </section>
        )}

        {activeRun && !loading && !detailLoading && (
          <Suspense
            fallback={
              <div className="card run-view-loading">
                正在加载结果与图表组件…
              </div>
            }
          >
            <RunView
              key={`${activeRun.trace_id}-${activeRun.status}`}
              run={activeRun}
              question={
                activeQuestion ||
                ("question" in activeRun ? activeRun.question : "")
              }
              workspaceName={
                currentWorkspace?.name ?? "当前工作空间"
              }
              continuing={loading}
              onChooseMetric={chooseClarification}
            />
          </Suspense>
        )}
      </main>
    </div>
  );
}

export default App;
