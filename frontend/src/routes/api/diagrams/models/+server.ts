import type { RequestHandler } from "@sveltejs/kit";
import { diagramApiEndpoint } from "../backend-url";

/**
 * API endpoint to retrieve the list of available diagram models.
 * 
 * This handler proxies the request to the backend diagram service's `/v1/models` endpoint
 * and returns the response directly to the client.
 * 
 * @returns A response containing the list of diagram models in JSON format.
 */
export const GET: RequestHandler = async ({ fetch }) => {
  const response = await fetch(diagramApiEndpoint("/v1/models"), {
    headers: {
      accept: "application/json",
      "ngrok-skip-browser-warning": "true",
    },
  });

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: {
      "content-type":
        response.headers.get("content-type") ?? "application/json",
      "cache-control": "no-cache",
    },
  });
};