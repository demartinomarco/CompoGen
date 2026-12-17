/** `gatewayFetch`: the single server → gateway path (headers, mock routing, failure mapping). */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const config = vi.hoisted(() => ({
  base: null as string | null,
  mock: false,
}));
vi.mock("./config", () => ({
  apiBaseUrl: () => config.base,
  mockEnabled: () => config.mock,
}));

const { gatewayFetch, json } = await import("./gateway");

const fetchMock = vi.fn();

beforeEach(() => {
  config.base = "http://api:8000";
  config.mock = false;
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(new Response("{}"));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("gatewayFetch", () => {
  it("adds the bearer token, client IP and a JSON content type", async () => {
    await gatewayFetch("/v1/x?y=1", {
      method: "POST",
      body: "{}",
      token: "tok",
      clientAddress: "10.0.0.1",
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api:8000/v1/x?y=1");
    const headers = init.headers as Headers;
    expect(headers.get("authorization")).toBe("Bearer tok");
    expect(headers.get("x-forwarded-for")).toBe("10.0.0.1");
    expect(headers.get("content-type")).toBe("application/json");
    // The helper-only fields never reach fetch.
    expect(init).not.toHaveProperty("token");
    expect(init).not.toHaveProperty("clientAddress");
  });

  it("keeps an explicit content type and sends no auth for anonymous calls", async () => {
    await gatewayFetch("/v1/x", {
      method: "POST",
      body: "a=b",
      headers: { "content-type": "text/plain" },
    });
    const headers = fetchMock.mock.calls[0][1].headers as Headers;
    expect(headers.get("content-type")).toBe("text/plain");
    expect(headers.has("authorization")).toBe(false);
  });

  it("503 with a hint when no gateway is configured", async () => {
    config.base = null;
    const response = await gatewayFetch("/v1/x");
    expect(response.status).toBe(503);
    expect((await response.json()).detail).toMatch(/API_URL/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("502 when the gateway is unreachable", async () => {
    fetchMock.mockRejectedValue(new TypeError("ECONNREFUSED"));
    const response = await gatewayFetch("/v1/x");
    expect(response.status).toBe(502);
    expect((await response.json()).detail).toMatch(/unreachable/);
  });

  it("rethrows aborts (browser went away) instead of mapping them to 502", async () => {
    fetchMock.mockRejectedValue(
      Object.assign(new Error("aborted"), { name: "AbortError" }),
    );
    await expect(gatewayFetch("/v1/x")).rejects.toMatchObject({
      name: "AbortError",
    });
  });

  it("routes to the in-process mock gateway when enabled", async () => {
    config.mock = true;
    const response = await gatewayFetch("/health");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(response.status).toBe(200);
    expect((await response.json()).service).toMatch(/mock/);
  });
});

describe("json", () => {
  it("serializes with status and extra headers", async () => {
    const response = json({ a: 1 }, 201, { "x-total-count": "3" });
    expect(response.status).toBe(201);
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(response.headers.get("x-total-count")).toBe("3");
    expect(await response.json()).toEqual({ a: 1 });
  });
});
