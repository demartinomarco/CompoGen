/** BFF login: the gateway token goes into the httpOnly cookie and never reaches the browser. */
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ gatewayFetch: vi.fn() }));
vi.mock("$lib/server/gateway", () => ({ gatewayFetch: mocks.gatewayFetch }));
vi.mock("$lib/server/config", () => ({ secureCookies: () => true }));

const { POST } = await import("./+server");

function login(body = '{"username":"u","password":"p"}') {
  const cookies = { set: vi.fn(), delete: vi.fn() };
  const response = POST({
    request: new Request("http://web.local/api/v1/auth/login", {
      method: "POST",
      body,
    }),
    cookies,
    getClientAddress: () => "203.0.113.5",
  } as never) as Promise<Response>;
  return { response, cookies };
}

beforeEach(() => mocks.gatewayFetch.mockReset());

describe("POST /api/v1/auth/login", () => {
  it("sets the session cookie and strips the token from the body", async () => {
    mocks.gatewayFetch.mockResolvedValue(
      Response.json({
        user: { username: "u" },
        can_save: true,
        token: "secret",
        expires_at: new Date(Date.now() + 60_000).toISOString(),
      }),
    );
    const { response, cookies } = login();
    const res = await response;
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({
      user: { username: "u" },
      can_save: true,
    });
    expect(cookies.set).toHaveBeenCalledWith(
      "compogen_session",
      "secret",
      expect.objectContaining({ httpOnly: true, sameSite: "lax" }),
    );
    expect(mocks.gatewayFetch).toHaveBeenCalledWith("/v1/auth/login", {
      method: "POST",
      body: '{"username":"u","password":"p"}',
      clientAddress: "203.0.113.5",
    });
  });

  it("relays gateway errors as readable details", async () => {
    mocks.gatewayFetch.mockResolvedValue(
      Response.json(
        { detail: "Invalid username or password." },
        { status: 401 },
      ),
    );
    const { response, cookies } = login();
    const res = await response;
    expect(res.status).toBe(401);
    expect((await res.json()).detail).toBe("Invalid username or password.");
    expect(cookies.set).not.toHaveBeenCalled();
  });

  it("502 when the gateway returns no token", async () => {
    mocks.gatewayFetch.mockResolvedValue(Response.json({ user: {} }));
    const { response, cookies } = login();
    expect((await response).status).toBe(502);
    expect(cookies.set).not.toHaveBeenCalled();
  });
});
