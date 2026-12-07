/** Server hook: CSRF guard for the JSON BFF and session resolution via `/v1/auth/me`. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ANONYMOUS_SESSION } from "$lib/api/schema";

const mocks = vi.hoisted(() => ({ gatewayFetch: vi.fn() }));
vi.mock("$lib/server/gateway", () => ({ gatewayFetch: mocks.gatewayFetch }));
vi.mock("$lib/server/config", () => ({ secureCookies: () => false }));

const { handle } = await import("./hooks.server");
const { cacheSession, forgetSession } =
  await import("$lib/server/sessionCache");

const user = { user: { username: "ada" }, can_save: true };

function event(
  path: string,
  {
    method = "GET",
    origin,
    token,
  }: { method?: string; origin?: string; token?: string } = {},
) {
  const url = new URL(`http://web.local${path}`);
  const headers: Record<string, string> = {};
  if (origin) headers.origin = origin;
  const cookies = {
    get: vi.fn(() => token),
    set: vi.fn(),
    delete: vi.fn(),
  };
  return {
    url,
    request: new Request(url, { method, headers }),
    cookies,
    locals: {} as { token: string | null; session: unknown },
  };
}

async function run(e: ReturnType<typeof event>) {
  const resolve = vi.fn(async () => new Response("page"));
  const response = await handle({ event: e as never, resolve });
  return { response, resolve };
}

beforeEach(() => {
  mocks.gatewayFetch.mockReset();
  for (const t of ["tok", "cached", "bad", "down", "anon"]) forgetSession(t);
});

describe("CSRF guard", () => {
  it("blocks cross-origin mutations of the BFF", async () => {
    const { response, resolve } = await run(
      event("/api/v1/generate", { method: "POST", origin: "http://evil" }),
    );
    expect(response.status).toBe(403);
    expect(resolve).not.toHaveBeenCalled();
  });

  it("allows same-origin mutations, safe methods and non-API paths", async () => {
    for (const e of [
      event("/api/v1/generate", { method: "POST", origin: "http://web.local" }),
      event("/api/v1/capabilities", { origin: "http://evil" }),
      event("/api/v1/generate", { method: "POST" }),
    ]) {
      const { resolve } = await run(e);
      expect(resolve).toHaveBeenCalled();
    }
  });
});

describe("session resolution", () => {
  it("no cookie: anonymous, no gateway call", async () => {
    const e = event("/");
    await run(e);
    expect(e.locals).toEqual({ token: null, session: ANONYMOUS_SESSION });
    expect(mocks.gatewayFetch).not.toHaveBeenCalled();
  });

  it("resolves and caches a valid session", async () => {
    mocks.gatewayFetch.mockResolvedValue(Response.json(user));
    const e = event("/", { token: "tok" });
    await run(e);
    expect(mocks.gatewayFetch).toHaveBeenCalledWith("/v1/auth/me", {
      token: "tok",
    });
    expect(e.locals).toEqual({ token: "tok", session: user });

    // Second request is served from the cache.
    const again = event("/", { token: "tok" });
    await run(again);
    expect(mocks.gatewayFetch).toHaveBeenCalledTimes(1);
    expect(again.locals.session).toEqual(user);
  });

  it("uses a cached session even on sessionless paths", async () => {
    cacheSession("cached", user as never);
    const e = event("/api/render", { token: "cached" });
    await run(e);
    expect(e.locals.token).toBe("cached");
  });

  it("skips the lookup for diagram renders", async () => {
    const e = event("/api/render", { token: "tok" });
    await run(e);
    expect(mocks.gatewayFetch).not.toHaveBeenCalled();
    expect(e.locals.token).toBeNull();
  });

  it.each([401, 403])("drops the cookie on %i", async (status) => {
    mocks.gatewayFetch.mockResolvedValue(new Response(null, { status }));
    const e = event("/", { token: "bad" });
    await run(e);
    expect(e.locals.token).toBeNull();
    expect(e.cookies.delete).toHaveBeenCalled();
  });

  it("drops the cookie when the token resolves to no user", async () => {
    mocks.gatewayFetch.mockResolvedValue(Response.json(ANONYMOUS_SESSION));
    const e = event("/", { token: "anon" });
    await run(e);
    expect(e.locals.token).toBeNull();
    expect(e.cookies.delete).toHaveBeenCalled();
  });

  it("keeps the cookie but acts anonymous when the gateway is down", async () => {
    mocks.gatewayFetch.mockResolvedValueOnce(
      new Response(null, { status: 502 }),
    );
    const e = event("/", { token: "down" });
    await run(e);
    expect(e.locals.token).toBe("down");
    expect(e.locals.session).toEqual(ANONYMOUS_SESSION);
    expect(e.cookies.delete).not.toHaveBeenCalled();

    mocks.gatewayFetch.mockRejectedValueOnce(new Error("boom"));
    const f = event("/", { token: "down" });
    await run(f);
    expect(f.locals.token).toBe("down");
    expect(f.cookies.delete).not.toHaveBeenCalled();
  });
});
