import {
  afterEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import {
  ApiError,
  getRunTrace,
  listRuns,
  login,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("API client", () => {
  it("sends JSON credentials to the login endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          access_token: "jwt-value",
          token_type: "bearer",
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await login(
      "demo@example.com",
      "DemoPass123!",
    );

    expect(result.access_token).toBe("jwt-value");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/login",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          email: "demo@example.com",
          password: "DemoPass123!",
        }),
      }),
    );
  });

  it("adds the JWT to authenticated requests", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response("[]", {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listRuns("secret-token");

    const [, options] = fetchMock.mock.calls[0] as [
      string,
      RequestInit,
    ];
    const headers = options.headers as Headers;
    expect(headers.get("Authorization")).toBe(
      "Bearer secret-token",
    );
  });

  it("formats FastAPI validation error arrays", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: [
              {
                msg: "thread_id must be a UUID",
              },
            ],
          }),
          {
            status: 422,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    await expect(
      getRunTrace("token", "bad"),
    ).rejects.toMatchObject({
      status: 422,
      detail: "thread_id must be a UUID",
    } satisfies Partial<ApiError>);
  });

  it("explains local backend connection failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("offline")),
    );

    await expect(listRuns("token")).rejects.toMatchObject({
      status: 0,
      detail:
        "无法连接到后端，请确认 Uvicorn 正在 8000 端口运行。",
    });
  });
});
