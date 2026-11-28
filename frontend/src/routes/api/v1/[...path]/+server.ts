/**
 * BFF proxy: `/api/v1/*` → gateway `/v1/*` with the session token from the httpOnly cookie.
 * Streams responses through (SSE for `/v1/generate`) and aborts upstream when the browser aborts.
 * Login/logout live in sibling routes because they set/clear the cookie.
 */
import type { RequestHandler } from "./$types";
import { gatewayFetch, json } from "$lib/server/gateway";
import { forgetSession } from "$lib/server/sessionCache";

const PASS_HEADERS = [
  "content-type",
  "cache-control",
  "retry-after",
  "x-ratelimit-limit",
  "x-ratelimit-remaining",
  "x-ratelimit-reset",
  "x-total-count",
];

/** Handled by sibling routes (they set/clear the session cookie); never proxied. */
const RESERVED = new Set(["auth/login", "auth/logout"]);

/**
 * Rebuilds the gateway path from the decoded rest parameter: rejects dot/empty segments (which would
 * let `..%2F` escape `/v1/` after URL normalization) and re-encodes each segment.
 */
function gatewayPath(raw: string): string | null {
  const segments = raw.split("/");
  if (segments.some((s) => s === "" || s === "." || s === "..")) return null;
  if (RESERVED.has(segments.join("/").toLowerCase())) return null;
  return `/v1/${segments.map(encodeURIComponent).join("/")}`;
}

const proxy: RequestHandler = async ({
  request,
  params,
  url,
  locals,
  getClientAddress,
}) => {
  const path = gatewayPath(params.path);
  if (!path) return json({ detail: "Not found." }, 404);
  const method = request.method;
  const hasBody = !["GET", "HEAD", "DELETE"].includes(method);
  const headers: Record<string, string> = {
    accept: request.headers.get("accept") ?? "application/json",
  };
  const contentType = request.headers.get("content-type");
  if (contentType) headers["content-type"] = contentType;

  let clientAddress: string | undefined;
  try {
    clientAddress = getClientAddress();
  } catch {
    clientAddress = undefined;
  }

  const upstream = await gatewayFetch(`${path}${url.search}`, {
    method,
    headers,
    body: hasBody ? await request.text() : undefined,
    signal: request.signal,
    token: locals.token,
    clientAddress,
  });
  // The UI's cached view of the session is stale after a session change (e.g. a password change).
  if (
    upstream.status === 401 ||
    (method !== "GET" && path.startsWith("/v1/auth/"))
  )
    forgetSession(locals.token);

  const responseHeaders = new Headers();
  for (const name of PASS_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  if ((upstream.headers.get("content-type") ?? "").includes("event-stream")) {
    responseHeaders.set("cache-control", "no-cache, no-transform");
    responseHeaders.set("x-accel-buffering", "no");
  }
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
};

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
