import { FormEvent, useState } from "react";
import { ApiError, login, register } from "../api";

interface LoginPageProps {
  onAuthenticated: (token: string, email: string) => void;
}

const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === "true";

export function LoginPage({
  onAuthenticated,
}: LoginPageProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState(
    DEMO_MODE ? "demo-user-1@example.com" : "",
  );
  const [password, setPassword] = useState(
    DEMO_MODE ? "DemoPass123!" : "",
  );
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "register") {
        await register(email, password);
      }
      const result = await login(email, password);
      onAuthenticated(result.access_token, email.trim().toLowerCase());
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "登录失败，请稍后重试。",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-story">
        <div className="brand brand--light">
          <span className="brand-mark">IA</span>
          <span>InsightAgent</span>
        </div>
        <div className="story-copy">
          <span className="eyebrow eyebrow--light">
            CONTROLLED DATA AGENT
          </span>
          <h1>
            让每一个数字，
            <br />
            都来自可验证的查询。
          </h1>
          <p>
            从自然语言到 PostgreSQL，只展示经过目录检索、SQL
            安全校验与真实执行的答案。
          </p>
          <div className="story-points">
            <div>
              <strong>01</strong>
              <span>先查目录，不把全库 Schema 塞给模型</span>
            </div>
            <div>
              <strong>02</strong>
              <span>口径有歧义时暂停澄清，而不是猜测</span>
            </div>
            <div>
              <strong>03</strong>
              <span>SQL 由 AST 校验，只读账号与 RLS 双重隔离</span>
            </div>
          </div>
        </div>
        <div className="story-orbit story-orbit--one" />
        <div className="story-orbit story-orbit--two" />
      </section>

      <section className="login-panel">
        <div className="login-card">
          <div className="login-heading">
            <span className="eyebrow">
              {mode === "login" ? "WELCOME BACK" : "CREATE ACCOUNT"}
            </span>
            <h2>
              {mode === "login" ? "登录工作台" : "注册新账号"}
            </h2>
            <p>
              {mode === "login"
                ? "使用已有账号进入你的 Workspace。"
                : "创建账号后会自动登录，并可创建自己的工作空间。"}
            </p>
          </div>

          <form className="form-stack" onSubmit={handleSubmit}>
            <label className="field">
              <span>邮箱</span>
              <input
                autoComplete="email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="name@example.com"
                required
              />
            </label>
            <label className="field">
              <span>密码</span>
              <input
                autoComplete={
                  mode === "login"
                    ? "current-password"
                    : "new-password"
                }
                type="password"
                minLength={8}
                value={password}
                onChange={(event) =>
                  setPassword(event.target.value)
                }
                placeholder="至少 8 位"
                required
              />
            </label>

            {error && (
              <div className="inline-alert inline-alert--danger">
                <strong>操作未完成</strong>
                <span>{error}</span>
              </div>
            )}

            <button
              className="button button--primary button--wide"
              disabled={submitting}
              type="submit"
            >
              {submitting
                ? "正在处理…"
                : mode === "login"
                  ? "进入工作台"
                  : "注册并登录"}
            </button>
          </form>

          {!DEMO_MODE && (
            <button
              className="text-switch"
              type="button"
              onClick={() => {
                setMode(mode === "login" ? "register" : "login");
                setError(null);
              }}
            >
              {mode === "login"
                ? "没有账号？先注册一个"
                : "已经有账号？返回登录"}
            </button>
          )}

          <div className="login-note">
            <span className="status-dot status-dot--green" />
            {DEMO_MODE
              ? "公网演示：已填入演示账号，可直接登录"
              : "本地演示：请确保后端运行在 8000 端口"}
          </div>
        </div>
      </section>
    </main>
  );
}
