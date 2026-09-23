import type { RequestHandler } from "@sveltejs/kit";
import { diagramApiEndpoint } from "../backend-url";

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
