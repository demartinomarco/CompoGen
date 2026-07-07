import type { RequestHandler } from "@sveltejs/kit";
import { diagramApiEndpoint } from "../backend-url";

export const POST: RequestHandler = async ({ request, fetch }) => {
  const body = await request.text();

  const response = await fetch(diagramApiEndpoint("/v1/diagrams/generate"), {
    method: "POST",
    headers: {
      "content-type": request.headers.get("content-type") ?? "application/json",
      accept: "application/x-ndjson",

      // Useful for ngrok free tunnels to skip the browser warning page.
      "ngrok-skip-browser-warning": "true",
    },
    body,
  });

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: {
      "content-type":
        response.headers.get("content-type") ?? "application/x-ndjson",
      "cache-control": "no-cache, no-transform",
      "x-accel-buffering": "no",
    },
  });
};
