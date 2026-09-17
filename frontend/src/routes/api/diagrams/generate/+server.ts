import type { RequestHandler } from "@sveltejs/kit";
import { diagramApiEndpoint } from "../backend-url";

/**
 * API endpoint that proxies requests to the backend diagram generation service.
 * 
 * This handler forwards the POST request body to the `/v1/diagrams/generate` endpoint 
 * and streams the `ndjson` response back to the client, ensuring that headers 
 * are configured to prevent buffering (essential for real-time streaming updates).
 */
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
