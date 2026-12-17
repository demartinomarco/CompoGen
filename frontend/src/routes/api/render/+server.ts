/**
 * Renders PlantUML to SVG through a plantuml-server (`PLANTUML_SERVER_URL`, e.g. the
 * `plantuml/plantuml-server` container). Replaces the old Java/jar spawn.
 *
 * Failures come back as a message, never as the server's error image (C19): on a non-ok
 * /svg/ response the same source is asked from /txt/, which answers 400 with a plain-text
 * report (version, offending line with caret, error class). The fixed boilerplate above it
 * is stripped and the report returned as JSON `{detail}` for the client to show as text.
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

/**
 * The plain-text error report plantuml-server serves at /txt/ for the same source: the
 * version line, "[From string (line N)]", the offending excerpt with a caret and the error
 * class. Everything above it (the "Welcome to PlantUML!" examples) is fixed boilerplate,
 * identical for every error, and is dropped. Returns null when the report is missing or in
 * an unrecognisable layout, so the caller can fall back to a generic message.
 */
async function errorReport(
  fetch: typeof globalThis.fetch,
  url: string,
): Promise<string | null> {
  try {
    // /txt/ answers 400 *with* the report for a syntax error: the status is expected.
    const response = await fetch(url, { signal: AbortSignal.timeout(15_000) });
    const text = await response.text();
    if (!text.trim()) return null;
    const lines = text.split("\n").map((line) => line.trim());
    let start = lines.findIndex((line) => line.startsWith("PlantUML version"));
    if (start === -1)
      start = lines.findIndex((line) => line.startsWith("[From string"));
    if (start === -1) return null;
    return lines
      .slice(start)
      .filter((line) => line.length > 0)
      .join("\n");
  } catch {
    return null;
  }
}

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
    const encoded = encodePlantUml(source);
    const response = await fetch(`${server}/svg/${encoded}`, {
      signal: AbortSignal.timeout(15_000),
    });
    const svg = await response.text();
    if (response.ok && svg.includes("<svg")) {
      return new Response(svg, {
        status: 200,
        headers: {
          "content-type": "image/svg+xml; charset=utf-8",
          "cache-control": "private, max-age=300",
          // Same-origin SVG: never let it run scripts if opened directly.
          "content-security-policy":
            "default-src 'none'; style-src 'unsafe-inline'; sandbox",
          "x-content-type-options": "nosniff",
        },
      });
    }
    if (!response.ok) {
      // C19: the error image is replaced by the server's own text report.
      const report = await errorReport(fetch, `${server}/txt/${encoded}`);
      return json(
        {
          detail: report ?? `PlantUML server error (${response.status}).`,
        },
        { status: 422 },
      );
    }
    return json(
      { detail: `PlantUML server error (${response.status}).` },
      { status: 502 },
    );
  } catch {
    return json(
      {
        detail: `The PlantUML server at ${server} is unreachable. Use the Graph view meanwhile.`,
      },
      { status: 502 },
    );
  }
};
