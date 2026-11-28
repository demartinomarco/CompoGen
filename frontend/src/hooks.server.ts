import type { Handle } from "@sveltejs/kit";
import { ANONYMOUS_SESSION, type SessionInfo } from "$lib/api/schema";
import { gatewayFetch } from "$lib/server/gateway";
import { SESSION_COOKIE, clearSessionCookie } from "$lib/server/session";
import {
  cacheSession,
  cachedSession,
  forgetSession,
} from "$lib/server/sessionCache";

/** Paths that never need the session (avoids a gateway round-trip per diagram render). */
const SESSIONLESS = ["/api/render"];

const SAFE_METHODS = ["GET", "HEAD", "OPTIONS"];

export const handle: Handle = async ({ event, resolve }) => {
  // CSRF defense in depth for the JSON BFF routes (SvelteKit's checkOrigin only covers form
  // content types; the session cookie is SameSite=Lax). Needs ORIGIN behind a reverse proxy.
  const origin = event.request.headers.get("origin");
  if (
    origin &&
    origin !== event.url.origin &&
    event.url.pathname.startsWith("/api/") &&
    !SAFE_METHODS.includes(event.request.method)
  ) {
    return new Response(
      JSON.stringify({ detail: "Cross-origin request blocked." }),
      {
        status: 403,
        headers: { "content-type": "application/json" },
      },
    );
  }
  event.locals.token = null;
  event.locals.session = ANONYMOUS_SESSION;

  const token = event.cookies.get(SESSION_COOKIE);
  const cached = token ? cachedSession(token) : null;
  if (token && cached) {
    event.locals.token = token;
    event.locals.session = cached;
  } else if (
    token &&
    !SESSIONLESS.some((p) => event.url.pathname.startsWith(p))
  ) {
    try {
      const response = await gatewayFetch("/v1/auth/me", { token });
      if (response.ok) {
        const session = (await response.json()) as SessionInfo;
        if (session.user) {
          event.locals.token = token;
          event.locals.session = session;
          cacheSession(token, session);
        } else {
          forgetSession(token);
          clearSessionCookie(event.cookies);
        }
      } else if (response.status === 401 || response.status === 403) {
        forgetSession(token);
        clearSessionCookie(event.cookies);
      } else {
        // Gateway down: keep the cookie, act anonymous for this request.
        event.locals.token = token;
      }
    } catch {
      event.locals.token = token;
    }
  }
  return resolve(event);
};
