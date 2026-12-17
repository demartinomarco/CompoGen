/**
 * BFF proxy `/api/v1/*` → gateway `/v1/*`: path hardening, token/body
 * forwarding, header allow-list, SSE pass-through and session-cache eviction.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  gatewayFetch: vi.fn(),
  forgetSession: vi.fn(),
}));
vi.mock("$lib/server/gateway", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/server/gateway")>()),
  gatewayFetch: mocks.gatewayFetch,
}));
vi.mock("$lib/server/sessionCache", () => ({
  forgetSession: mocks.forgetSession,
}));

const route = await import("./+server");

type Init = {
  method?: string;
  body?: string;
  headers?: Record<string, string>;
  search?: string;
  token?: string | null;
  clientAddress?: () => string;
};

function call(path: string, init: Init = {}) {
  const method = init.method ?? "GET";
  // `params.path` is the decoded rest parameter; the URL carries it encoded.
  const encoded = path.split("/").map(encodeURIComponent).join("/");
  const url = new URL(`http://web.local/api/v1/${encoded}${init.search ?? ""}`);
  const request = new Request(url, {
    method,
    body: init.body,
    headers: init.headers,
  });
  const handler = route[method as "GET"];
  return handler({
    request,
    params: { path },
    url,
    locals: { token: init.token ?? null },
    getClientAddress: init.clientAddress ?? (() => "203.0.113.5"),
  } as never) as Promise<Response>;
}

beforeEach(() => {
  mocks.gatewayFetch.mockReset();
  mocks.forgetSession.mockReset();
  mocks.gatewayFetch.mockResolvedValue(
    new Response('{"ok":true}', {
      headers: { "content-type": "application/json" },
    }),
  );
});

describe("BFF proxy: paths", () => {
  it.each(["a/../b", "./capabilities", "items//x", "..", ""])(
    "rejects dot/empty segments (%j) without calling the gateway",
    async (path) => {
      const response = await call(path);
      expect(response.status).toBe(404);
      expect(mocks.gatewayFetch).not.toHaveBeenCalled();
    },
  );

  it.each(["auth/login", "auth/logout", "Auth/Login"])(
    "never proxies the cookie-setting route %s",
    async (path) => {
      const response = await call(path, { method: "POST", body: "{}" });
      expect(response.status).toBe(404);
      expect(mocks.gatewayFetch).not.toHaveBeenCalled();
    },
  );

  it("re-encodes each segment and keeps the query string", async () => {
    await call("items/a b?c", { search: "?page=2" });
    expect(mocks.gatewayFetch.mock.calls[0][0]).toBe(
      "/v1/items/a%20b%3Fc?page=2",
    );
  });
});

describe("BFF proxy: forwarding", () => {
  it("forwards method, body, content type, token and client address", async () => {
    await call("generate", {
      method: "POST",
      body: '{"specification":"x"}',
      headers: {
        "content-type": "application/json",
        accept: "text/event-stream",
        cookie: "compogen_session=secret",
      },
      token: "tok",
    });
    const [path, init] = mocks.gatewayFetch.mock.calls[0];
    expect(path).toBe("/v1/generate");
    expect(init).toMatchObject({
      method: "POST",
      body: '{"specification":"x"}',
      token: "tok",
      clientAddress: "203.0.113.5",
      headers: {
        accept: "text/event-stream",
        "content-type": "application/json",
      },
    });
    // The browser's cookie never reaches the gateway.
    expect(init.headers).not.toHaveProperty("cookie");
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("sends no body for GET/DELETE and defaults accept to JSON", async () => {
    await call("generations/g1", { method: "DELETE" });
    const init = mocks.gatewayFetch.mock.calls[0][1];
    expect(init.body).toBeUndefined();
    expect(init.headers.accept).toBe("application/json");
  });

  it("tolerates an unavailable client address", async () => {
    await call("capabilities", {
      clientAddress: () => {
        throw new Error("no address");
      },
    });
    expect(mocks.gatewayFetch.mock.calls[0][1].clientAddress).toBeUndefined();
  });
});

describe("BFF proxy: responses", () => {
  it("passes status and only allow-listed headers", async () => {
    mocks.gatewayFetch.mockResolvedValue(
      new Response("[]", {
        status: 429,
        headers: {
          "content-type": "application/json",
          "retry-after": "7",
          "x-total-count": "12",
          "set-cookie": "gateway=leak",
          server: "uvicorn",
        },
      }),
    );
    const response = await call("generations");
    expect(response.status).toBe(429);
    expect(response.headers.get("retry-after")).toBe("7");
    expect(response.headers.get("x-total-count")).toBe("12");
    expect(response.headers.get("set-cookie")).toBeNull();
    expect(response.headers.get("server")).toBeNull();
  });

  it("streams SSE through with buffering disabled", async () => {
    const encoder = new TextEncoder();
    mocks.gatewayFetch.mockResolvedValue(
      new Response(
        new ReadableStream({
          start(c) {
            c.enqueue(encoder.encode("event: status\ndata: {}\n\n"));
            c.close();
          },
        }),
        { headers: { "content-type": "text/event-stream" } },
      ),
    );
    const response = await call("generate", { method: "POST", body: "{}" });
    expect(response.headers.get("content-type")).toBe("text/event-stream");
    expect(response.headers.get("cache-control")).toBe(
      "no-cache, no-transform",
    );
    expect(response.headers.get("x-accel-buffering")).toBe("no");
    expect(await response.text()).toBe("event: status\ndata: {}\n\n");
  });

  it("evicts the cached session on 401 and on auth mutations", async () => {
    mocks.gatewayFetch.mockResolvedValue(new Response(null, { status: 401 }));
    await call("generations", { token: "t1" });
    expect(mocks.forgetSession).toHaveBeenCalledWith("t1");

    mocks.forgetSession.mockReset();
    mocks.gatewayFetch.mockResolvedValue(new Response(null, { status: 204 }));
    await call("auth/password", { method: "POST", body: "{}", token: "t2" });
    expect(mocks.forgetSession).toHaveBeenCalledWith("t2");

    mocks.forgetSession.mockReset();
    mocks.gatewayFetch.mockResolvedValue(new Response("{}"));
    await call("auth/me", { token: "t3" });
    expect(mocks.forgetSession).not.toHaveBeenCalled();
  });
});
