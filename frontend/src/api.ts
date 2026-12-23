import type {
  AgentRunRequest,
  AgentRunResponse,
  RunHistoryItem,
  RunTraceResponse,
  TokenResponse,
  User,
  Workspace,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(
  /\/$/,
  "",
);

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function formatDetail(payload: unknown, fallback: string): string {
  if (
    payload &&
    typeof payload === "object" &&
    "detail" in payload
  ) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string") {
      return detail;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (
            item &&
            typeof item === "object" &&
            "msg" in item
          ) {
            return String((item as { msg: unknown }).msg);
          }
          return String(item);
        })
        .join("；");
    }
  }
  return fallback;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      0,
      "无法连接到后端，请确认 Uvicorn 正在 8000 端口运行。",
    );
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      formatDetail(
        payload,
        `请求失败（HTTP ${response.status}）`,
      ),
    );
  }
  return payload as T;
}

export function login(
  email: string,
  password: string,
): Promise<TokenResponse> {
  return request<TokenResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function register(
  email: string,
  password: string,
): Promise<User> {
  return request<User>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function getWorkspaces(
  token: string,
): Promise<Workspace[]> {
  return request<Workspace[]>("/api/workspaces", {}, token);
}

export function createWorkspace(
  token: string,
  name: string,
  slug: string,
): Promise<Workspace> {
  return request<Workspace>(
    "/api/workspaces",
    {
      method: "POST",
      body: JSON.stringify({ name, slug }),
    },
    token,
  );
}

export function runAgent(
  token: string,
  workspaceId: number,
  payload: AgentRunRequest,
): Promise<AgentRunResponse> {
  return request<AgentRunResponse>(
    `/api/workspaces/${workspaceId}/agent/run`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    token,
  );
}

export function listRuns(
  token: string,
  limit = 30,
): Promise<RunHistoryItem[]> {
  return request<RunHistoryItem[]>(
    `/api/runs?limit=${limit}`,
    {},
    token,
  );
}

export function getRunTrace(
  token: string,
  traceId: string,
): Promise<RunTraceResponse> {
  return request<RunTraceResponse>(
    `/api/runs/${encodeURIComponent(traceId)}`,
    {},
    token,
  );
}
