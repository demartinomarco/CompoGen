/** Server hook: CSRF guard for the JSON BFF, session resolution via `/v1/auth/me`
 *  and the theme cookie rendered into the %theme% placeholder. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ResolveOptions } from "@sveltejs/kit";
import { ANONYMOUS_SESSION } from "$lib/api/schema";
import { SESSION_COOKIE } from "$lib/server/session";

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
    theme,
  }: {
    method?: string;
    origin?: string;
    token?: string;
    theme?: string;
  } = {},
) {
  const url = new URL(`http://web.local${path}`);
  const headers: Record<string, string> = {};
  if (origin) headers.origin = origin;
  const jar: Record<string, string> = {};
  if (token !== undefined) jar[SESSION_COOKIE] = token;
  if (theme !== undefined) jar.theme = theme;
  const cookies = {
    get: vi.fn((name: string) => jar[name]),
    set: vi.fn(),
    delete: vi.fn(),
  };
  return {
    url,
    request: new Request(url, { method, headers }),
    cookies,
    locals: {} as { token: string | null; session: unknown; theme: string },
  };
}

async function run(e: ReturnType<typeof event>) {
  type Chunk = { html: string; done: boolean };
  let pageChunk: ((chunk: Chunk) => string) | null = null;
  const resolve = vi.fn(
    async (_event: unknown, options?: ResolveOptions) => {
      pageChunk =
        (options?.transformPageChunk as
          | ((chunk: Chunk) => string)
          | undefined) ?? null;
      return new Response("page");
    },
  );
  const response = await handle({ event: e as never, resolve });
  return { response, resolve, pageChunk: () => pageChunk };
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
    expect(e.locals).toEqual({
      token: null,
      session: ANONYMOUS_SESSION,
      theme: "system",
    });
    expect(mocks.gatewayFetch).not.toHaveBeenCalled();
  });

  it("resolves and caches a valid session", async () => {
    mocks.gatewayFetch.mockResolvedValue(Response.json(user));
    const e = event("/", { token: "tok" });
    await run(e);
    expect(mocks.gatewayFetch).toHaveBeenCalledWith("/v1/auth/me", {
      token: "tok",
    });
    expect(e.locals).toEqual({
      token: "tok",
      session: user,
      theme: "system",
    });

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

describe("theme cookie", () => {
  it("renders an explicit dark/light choice into the page", async () => {
    for (const mode of ["dark", "light"] as const) {
      const e = event("/", { theme: mode });
      const { pageChunk } = await run(e);
      expect(e.locals.theme).toBe(mode);
      expect(pageChunk()!({ html: '<html class="%theme%">', done: false })).toBe(
        `<html class="${mode}">`,
      );
    }
  });

  it("falls back to system for a missing, empty or invalid cookie", async () => {
    const themes = [
      undefined,
      "",
      "system",
      'dark"><script>alert(1)</script>',
      "DARK",
    ];
    for (const theme of themes) {
      const e = event("/", { theme });
      const { pageChunk } = await run(e);
      expect(e.locals.theme).toBe("system");
      // The placeholder must still be replaced (with an empty class), and the
      // user-controlled value must never reach the HTML.
      expect(
        pageChunk()!({ html: '<html class="%theme%">', done: false }),
      ).toBe('<html class="">');
    }
  });
});
