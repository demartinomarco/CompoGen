/**
 * Renders PlantUML to SVG through a plantuml-server (`PLANTUML_SERVER_URL`, e.g. the
 * `plantuml/plantuml-server` container). Replaces the old Java/jar spawn.
 */
import { json } from "@sveltejs/kit";
import type { RequestHandler } from "./$types";
import { plantumlServerUrl } from "$lib/server/config";
import { encodePlantUml } from "$lib/server/plantuml";

const MAX_SOURCE = 64_000;

/**
 * Preprocessor directives that make the PlantUML server read files, URLs or its environment
 * (SSRF / secret disclosure through the rendered image). Component diagrams never need them.
 */
const UNSAFE_DIRECTIVE =
  /^\s*!(include\w*|import)\b|!theme\s+\S+\s+from\b|%(getenv|load_json|file_exists|dirpath|filename|get_all_stdlib)\b/im;

export const POST: RequestHandler = async ({ request, fetch }) => {
  const { source } = (await request.json().catch(() => ({}))) as {
    source?: unknown;
  };
  if (typeof source !== "string" || !source.trim()) {
    return json({ detail: "Missing PlantUML source." }, { status: 400 });
  }
  if (source.length > MAX_SOURCE) {
    return json(
      { detail: "The diagram is too large to render." },
      { status: 413 },
    );
  }
  if (UNSAFE_DIRECTIVE.test(source)) {
    return json(
      {
        detail:
          "The diagram uses PlantUML includes or environment functions, which are not rendered. Use the Graph view.",
      },
      { status: 422 },
    );
  }
  const server = plantumlServerUrl();
  if (!server) {
    return json(
      {
        detail:
          "Image rendering is not configured (set PLANTUML_SERVER_URL to a plantuml-server). Use the Graph view meanwhile.",
        code: "renderer_not_configured",
      },
      { status: 503 },
    );
  }
  try {
    const response = await fetch(`${server}/svg/${encodePlantUml(source)}`, {
      signal: AbortSignal.timeout(15_000),
    });
    const svg = await response.text();
    // plantuml-server answers syntax errors with an SVG error image and status 400: pass it through.
    if (!svg.includes("<svg")) {
      return json(
        { detail: `PlantUML server error (${response.status}).` },
        { status: 502 },
      );
    }
    return new Response(svg, {
      status: response.ok ? 200 : 422,
      headers: {
        "content-type": "image/svg+xml; charset=utf-8",
        "cache-control": "private, max-age=300",
        // Same-origin SVG: never let it run scripts if opened directly.
        "content-security-policy":
          "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        "x-content-type-options": "nosniff",
      },
    });
  } catch {
    return json(
      {
        detail: `The PlantUML server at ${server} is unreachable. Use the Graph view meanwhile.`,
      },
      { status: 502 },
    );
  }
};
