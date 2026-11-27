/**
 * BFF proxy: `/api/v1/*` → gateway `/v1/*` with the session token from the httpOnly cookie.
 * Streams responses through (SSE for `/v1/generate`) and aborts upstream when the browser aborts.
 * Login/logout live in sibling routes because they set/clear the cookie.
 */
import type { RequestHandler } from "./$types";
import { gatewayFetch } from "$lib/server/gateway";

const PASS_HEADERS = [
  "content-type",
  "cache-control",
  "retry-after",
  "x-ratelimit-limit",
  "x-ratelimit-remaining",
  "x-ratelimit-reset",
];

const proxy: RequestHandler = async ({
  request,
  params,
  url,
  locals,
  getClientAddress,
}) => {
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

  const upstream = await gatewayFetch(`/v1/${params.path}${url.search}`, {
    method,
    headers,
    body: hasBody ? await request.text() : undefined,
    signal: request.signal,
    token: locals.token,
    clientAddress,
  });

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
