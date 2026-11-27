import { json } from "@sveltejs/kit";
import type { RequestHandler } from "./$types";
import { mockEnabled } from "$lib/server/config";

/** Liveness probe for the container healthcheck (does not call the gateway). */
export const GET: RequestHandler = () =>
  json({ status: "ok", service: "web", mock: mockEnabled() });
