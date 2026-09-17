import type { RequestHandler } from "@sveltejs/kit";
import { diagramApiEndpoint } from "../backend-url";

/**
 * API endpoint that fetches dataset items for diagrams from the backend.
 *
 * Proxies the request to the `/v1/dataset-items` backend endpoint with
 * appropriate headers to bypass browser warnings and specify JSON acceptance.
 *
 * @returns A Response object containing the dataset items in JSON format.
 */
export const GET: RequestHandler = async ({ fetch }) => {
  const response = await fetch(diagramApiEndpoint("/v1/dataset-items"), {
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
