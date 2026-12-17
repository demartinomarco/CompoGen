/** Session adapter: token extraction from the gateway's login response and cookie handling. */
import { describe, expect, it, vi } from "vitest";
import type { Cookies } from "@sveltejs/kit";

vi.mock("./config", () => ({ secureCookies: () => true }));

const {
  SESSION_COOKIE,
  clearSessionCookie,
  extractToken,
  setSessionCookie,
  withoutToken,
} = await import("./session");

const WEEK = 60 * 60 * 24 * 7;

describe("extractToken", () => {
  it("reads the token from the body (any accepted key)", () => {
    for (const key of ["token", "access_token", "session_token"]) {
      expect(extractToken(new Response(), { [key]: "abc" })).toEqual({
        token: "abc",
        maxAge: WEEK,
      });
    }
  });

  it("derives max-age from expires_in or a future expires_at", () => {
    expect(
      extractToken(new Response(), { token: "t", expires_in: 60.9 })?.maxAge,
    ).toBe(60);
    const at = new Date(Date.now() + 3_600_000).toISOString();
    const maxAge = extractToken(new Response(), {
      token: "t",
      expires_at: at,
    })!.maxAge;
    expect(maxAge).toBeGreaterThan(3590);
    expect(maxAge).toBeLessThanOrEqual(3600);
    // A past or invalid expiry falls back to a week.
    expect(
      extractToken(new Response(), { token: "t", expires_at: "1999-01-01" })
        ?.maxAge,
    ).toBe(WEEK);
  });

  it("falls back to the Authorization header and then Set-Cookie", () => {
    const viaHeader = new Response(null, {
      headers: { authorization: "Bearer  hdr " },
    });
    expect(extractToken(viaHeader, {})?.token).toBe("hdr");

    const headers = new Headers();
    headers.append("set-cookie", "other=x; Path=/");
    headers.append("set-cookie", "session=a%20b; HttpOnly");
    expect(extractToken(new Response(null, { headers }), null)?.token).toBe(
      "a b",
    );
  });

  it("returns null without any token", () => {
    expect(extractToken(new Response(), { user: {} })).toBeNull();
    expect(extractToken(new Response(), { token: "" })).toBeNull();
    expect(extractToken(new Response(), "text")).toBeNull();
  });
});

describe("withoutToken", () => {
  it("strips token and expiry fields before the body reaches the browser", () => {
    expect(
      withoutToken({
        user: { username: "u" },
        can_save: true,
        token: "t",
        access_token: "t",
        session_token: "t",
        expires_at: "x",
        expires_in: 1,
      }),
    ).toEqual({ user: { username: "u" }, can_save: true });
  });

  it("passes non-objects through", () => {
    expect(withoutToken(null)).toBeNull();
    expect(withoutToken("s")).toBe("s");
  });
});

describe("session cookie", () => {
  it("is httpOnly, SameSite=Lax, site-wide", () => {
    const cookies = { set: vi.fn(), delete: vi.fn() };
    setSessionCookie(cookies as unknown as Cookies, "tok", 99);
    expect(cookies.set).toHaveBeenCalledWith(SESSION_COOKIE, "tok", {
      path: "/",
      httpOnly: true,
      sameSite: "lax",
      secure: true,
      maxAge: 99,
    });
    clearSessionCookie(cookies as unknown as Cookies);
    expect(cookies.delete).toHaveBeenCalledWith(SESSION_COOKIE, { path: "/" });
  });
});
