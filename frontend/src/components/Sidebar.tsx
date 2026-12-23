import type {
  RunHistoryItem,
  RunStatus,
  Workspace,
} from "../types";

interface SidebarProps {
  email: string;
  workspaces: Workspace[];
  workspaceId: number | null;
  history: RunHistoryItem[];
  activeTraceId: string | null;
  historyLoading: boolean;
  onWorkspaceChange: (workspaceId: number) => void;
  onNewQuestion: () => void;
  onOpenHistory: (item: RunHistoryItem) => void;
  onLogout: () => void;
}

const statusLabel: Record<RunStatus, string> = {
  completed: "已完成",
  needs_clarification: "待澄清",
  no_results: "无结果",
  failed: "失败",
};

const roleLabel: Record<Workspace["role"], string> = {
  owner: "所有者",
  admin: "管理员",
  analyst: "分析员",
  viewer: "只读",
};

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

export function Sidebar({
  email,
  workspaces,
  workspaceId,
  history,
  activeTraceId,
  historyLoading,
  onWorkspaceChange,
  onNewQuestion,
  onOpenHistory,
  onLogout,
}: SidebarProps) {
  const currentWorkspace = workspaces.find(
    (item) => item.id === workspaceId,
  );

  return (
    <aside className="sidebar">
      <div className="sidebar__brand">
        <div className="brand brand--light">
          <span className="brand-mark">IA</span>
          <span>InsightAgent</span>
        </div>
        <span className="version-pill">v0.1</span>
      </div>

      <div className="workspace-switcher">
        <label htmlFor="workspace-select">当前工作空间</label>
        <div className="select-wrap">
          <select
            id="workspace-select"
            value={workspaceId ?? ""}
            onChange={(event) =>
              onWorkspaceChange(Number(event.target.value))
            }
          >
            {workspaces.map((workspace) => (
              <option key={workspace.id} value={workspace.id}>
                {workspace.name}
              </option>
            ))}
          </select>
        </div>
        {currentWorkspace && (
          <div className="workspace-meta">
            <code>{currentWorkspace.slug}</code>
            <span className={`role-pill role-pill--${currentWorkspace.role}`}>
              {roleLabel[currentWorkspace.role]}
            </span>
          </div>
        )}
      </div>

      <button
        className="button button--sidebar-new"
        type="button"
        onClick={onNewQuestion}
      >
        <span className="plus-icon">＋</span>
        开始新提问
      </button>

      <div className="history-section">
        <div className="sidebar-section-title">
          <span>最近运行</span>
          <span className="count-pill">{history.length}</span>
        </div>

        <div className="history-list">
          {historyLoading && (
            <div className="history-skeleton">
              <span />
              <span />
              <span />
            </div>
          )}
          {!historyLoading && history.length === 0 && (
            <div className="history-empty">
              当前空间还没有运行记录。
              <br />
              从右侧提出第一个问题。
            </div>
          )}
          {!historyLoading &&
            history.map((item) => (
              <button
                key={item.trace_id}
                className={`history-item ${
                  activeTraceId === item.trace_id
                    ? "history-item--active"
                    : ""
                }`}
                type="button"
                onClick={() => onOpenHistory(item)}
              >
                <span
                  className={`status-orb status-orb--${item.status}`}
                />
                <span className="history-item__body">
                  <span className="history-item__question">
                    {item.question}
                  </span>
                  <span className="history-item__meta">
                    <span>{statusLabel[item.status]}</span>
                    <span>{formatTime(item.created_at)}</span>
                  </span>
                </span>
              </button>
            ))}
        </div>
      </div>

      <div className="sidebar__footer">
        <div className="avatar">
          {email.slice(0, 1).toUpperCase()}
        </div>
        <div className="user-copy">
          <strong title={email}>{email}</strong>
          <span>已安全登录</span>
        </div>
        <button
          className="icon-button"
          type="button"
          title="退出登录"
          onClick={onLogout}
        >
          退出
        </button>
      </div>
    </aside>
  );
}
