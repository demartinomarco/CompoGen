import type { RequestHandler } from "./$types";
import { gatewayFetch } from "$lib/server/gateway";
import { clearSessionCookie } from "$lib/server/session";
import { forgetSession } from "$lib/server/sessionCache";

export const POST: RequestHandler = async ({ cookies, locals }) => {
  forgetSession(locals.token);
  if (locals.token) {
    await gatewayFetch("/v1/auth/logout", {
      method: "POST",
      token: locals.token,
    }).catch(() => null);
  }
  clearSessionCookie(cookies);
  return new Response(null, { status: 204 });
};
