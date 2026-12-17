/**
 * Session adapter between the browser (httpOnly cookie set by the BFF) and the gateway
 * (`Authorization: Bearer <token>`). M5 decides how the gateway hands out the token; `extractToken`
 * accepts the likely shapes so aligning is a one-line change (see docs/api-gaps.md G3).
 */
import type { Cookies } from "@sveltejs/kit";
import { secureCookies } from "./config";

export const SESSION_COOKIE = "compogen_session";
const DEFAULT_MAX_AGE = 60 * 60 * 24 * 7;

/** Gateway cookie names we accept when the token comes back as `Set-Cookie`. */
const GATEWAY_COOKIE_NAMES = ["session", "compogen_session", "access_token"];

export function extractToken(
  response: Response,
  body: unknown,
): { token: string; maxAge: number } | null {
  const record =
    typeof body === "object" && body !== null
      ? (body as Record<string, unknown>)
      : {};
  const maxAge = expiresToMaxAge(record.expires_at ?? record.expires_in);
  for (const key of ["token", "access_token", "session_token"]) {
    const value = record[key];
    if (typeof value === "string" && value) return { token: value, maxAge };
  }
  const auth = response.headers.get("authorization");
  if (auth?.toLowerCase().startsWith("bearer ")) {
    return { token: auth.slice(7).trim(), maxAge };
  }
  const setCookie = response.headers.getSetCookie?.() ?? [];
  for (const cookie of setCookie) {
    const [pair] = cookie.split(";");
    const eq = pair.indexOf("=");
    const name = pair.slice(0, eq).trim();
    if (GATEWAY_COOKIE_NAMES.includes(name)) {
      return { token: decodeURIComponent(pair.slice(eq + 1).trim()), maxAge };
    }
  }
  return null;
}

function expiresToMaxAge(value: unknown): number {
  if (typeof value === "number" && value > 0) return Math.floor(value);
  if (typeof value === "string") {
    const seconds = Math.floor((Date.parse(value) - Date.now()) / 1000);
    if (seconds > 0) return seconds;
  }
  return DEFAULT_MAX_AGE;
}

export function setSessionCookie(
  cookies: Cookies,
  token: string,
  maxAge = DEFAULT_MAX_AGE,
) {
  cookies.set(SESSION_COOKIE, token, {
    path: "/",
    httpOnly: true,
    sameSite: "lax",
    secure: secureCookies(),
    maxAge,
  });
}

export function clearSessionCookie(cookies: Cookies) {
  cookies.delete(SESSION_COOKIE, { path: "/" });
}

/** Strips the token fields before a login response reaches the browser. */
export function withoutToken<T>(body: T): T {
  if (typeof body !== "object" || body === null) return body;
  const copy = { ...(body as Record<string, unknown>) };
  for (const key of [
    "token",
    "access_token",
    "session_token",
    "expires_at",
    "expires_in",
  ])
    delete copy[key];
  return copy as T;
}
