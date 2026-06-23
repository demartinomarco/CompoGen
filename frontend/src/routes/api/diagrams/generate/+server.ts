import { DIAGRAM_API_URL } from "$env/static/private";
import { json, type RequestHandler } from "@sveltejs/kit";

export const POST: RequestHandler = async ({ request, fetch }) => {
  const payload = await request.json();

  const response = await fetch(DIAGRAM_API_URL, {
    method: "POST",
    headers: {
      "content-type": "application/json",

      // Useful for ngrok free tunnels to skip the browser warning page.
      "ngrok-skip-browser-warning": "true",
    },
    body: JSON.stringify(payload),
  });

  const text = await response.text();

  if (!response.ok) {
    return new Response(text, {
      status: response.status,
      headers: {
        "content-type": response.headers.get("content-type") ?? "text/plain",
      },
    });
  }

  try {
    return json(JSON.parse(text));
  } catch {
    return new Response(text, {
      status: response.status,
      headers: {
        "content-type": response.headers.get("content-type") ?? "text/plain",
      },
    });
  }
};
