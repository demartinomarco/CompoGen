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
  //
  // `event.url.origin` comes from the ORIGIN env (adapter-node), which is the canonical public
  // URL behind a proxy but a single fixed value — opening the plain local run via 127.0.0.1 or
  // a LAN address would then never match the browser's own Origin. Accept the origin implied by
  // the request's Host header too: a browser never lets a cross-site request carry a Host the
  // attacker doesn't control, so Host-matching is still a same-origin request, not a bypass.
  const origin = event.request.headers.get("origin");
  const host = event.request.headers.get("host");
  const hostOrigin = host ? `${event.url.protocol}//${host}` : null;
  if (
    origin &&
    origin !== event.url.origin &&
    origin !== hostOrigin &&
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

  // Theme: only an explicit choice — the cookie written when the user toggles the
  // theme (+layout.svelte) — is rendered server-side, into the %theme% placeholder
  // of app.html. Without it, the inline script in app.html resolves the OS
  // preference before the first paint. The value is validated before it reaches
  // the HTML (the cookie is user-controlled).
  const cookieTheme = event.cookies.get("theme");
  const theme =
    cookieTheme === "dark" || cookieTheme === "light" ? cookieTheme : "system";
  event.locals.theme = theme;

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
  return resolve(event, {
    transformPageChunk: ({ html }) =>
      html.replace("%theme%", theme === "system" ? "" : theme),
  });
};
