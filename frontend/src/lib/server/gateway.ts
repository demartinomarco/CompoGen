/**
 * The single place where the web server talks to the backend gateway (`api`, PLAN §3.1).
 *
 * `gatewayFetch` is a `fetch` over gateway paths (`/v1/...`): it adds the bearer token and the client IP
 * (for per-IP rate limits) and routes to the mock gateway when `mockEnabled()`. Everything else (BFF
 * proxy, hooks, page loads) goes through it, so switching to the real gateway is only `API_URL=...`.
 */
import createClient from "openapi-fetch";
import type { paths } from "$lib/api/types";
import { apiBaseUrl, mockEnabled } from "./config";

export type GatewayInit = RequestInit & {
  token?: string | null;
  clientAddress?: string;
};

export function json(body: unknown, status = 200, headers?: HeadersInit) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

export async function gatewayFetch(
  path: string,
  init: GatewayInit = {},
): Promise<Response> {
  const { token, clientAddress, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (token) headers.set("authorization", `Bearer ${token}`);
  if (clientAddress) headers.set("x-forwarded-for", clientAddress);
  if (rest.body && !headers.has("content-type"))
    headers.set("content-type", "application/json");

  if (mockEnabled()) {
    const { handleMock } = await import("./mock");
    return handleMock(
      new Request(`http://mock.local${path}`, { ...rest, headers }),
    );
  }
  const base = apiBaseUrl();
  if (!base) {
    return json(
      {
        detail:
          "The backend gateway is not configured. Set API_URL (or MOCK_API=1 for the demo data).",
      },
      503,
    );
  }
  try {
    return await fetch(`${base}${path}`, { ...rest, headers });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    return json(
      { detail: `The backend gateway is unreachable (${base}).` },
      502,
    );
  }
}

/** Typed client over `gatewayFetch` for server loads (`+page.server.ts`, hooks). */
export function gateway(token?: string | null, clientAddress?: string) {
  return createClient<paths>({
    baseUrl: "http://gateway.internal",
    fetch: (request: Request) => {
      const url = new URL(request.url);
      return gatewayFetch(url.pathname + url.search, {
        method: request.method,
        headers: request.headers,
        body: ["GET", "HEAD"].includes(request.method)
          ? undefined
          : request.body,
        // @ts-expect-error -- required by undici for streamed request bodies
        duplex: "half",
        signal: request.signal,
        token,
        clientAddress,
      });
    },
  });
}
