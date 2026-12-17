import { json } from "@sveltejs/kit";
import type { RequestHandler } from "./$types";
import { gatewayFetch } from "$lib/server/gateway";
import { errorDetail } from "$lib/api/errors";
import {
  extractToken,
  setSessionCookie,
  withoutToken,
} from "$lib/server/session";

export const POST: RequestHandler = async ({
  request,
  cookies,
  getClientAddress,
}) => {
  const credentials = await request.text();
  const upstream = await gatewayFetch("/v1/auth/login", {
    method: "POST",
    body: credentials,
    clientAddress: getClientAddress(),
  });
  const body = await upstream.json().catch(() => ({}));
  if (!upstream.ok) {
    return json(
      { detail: errorDetail(body, "Login failed.") },
      { status: upstream.status },
    );
  }
  const session = extractToken(upstream, body);
  if (!session) {
    return json(
      {
        detail:
          "The gateway did not return a session token (see docs/api-gaps.md G3).",
      },
      { status: 502 },
    );
  }
  setSessionCookie(cookies, session.token, session.maxAge);
  return json(withoutToken(body));
};
