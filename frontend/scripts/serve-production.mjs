/**
 * Production server for the CompoGen web app (SvelteKit + adapter-node).
 *
 * `node build` (the stock adapter-node entrypoint, see Docker/web/Dockerfile) already serves the
 * static assets from `build/client` with gzip/brotli: the builder precompresses them (`.gz`/`.br`
 * siblings, `precompress: true` by default) and sirv negotiates via Accept-Encoding. What it does
 * NOT compress is the dynamic side — the SSR HTML pages and the JSON/SVG BFF responses — because
 * those are generated per request.
 *
 * This script wraps the very same adapter-node handler and adds dynamic compression (brotli
 * preferred, gzip fallback, Node's built-in zlib only) for those responses. It is a serving-layer
 * concern: no app code, routes or behaviour change.
 *
 * Deliberately passed through untouched (streaming, already encoded or non-compressible):
 *   - /_app/**        static assets: sirv already serves the precompressed .br/.gz variants
 *   - /api/v1/**      the BFF proxy, which streams SSE generation events (compression would
 *                     break the stream semantics)
 *   - HEAD requests, 1xx/204/304 responses, responses that already carry Content-Encoding, and
 *     content types that are not compressible (images, fonts, ...)
 *
 * Usage:
 *   node scripts/serve-production.mjs
 *
 * Environment: same as `node build` (PORT, HOST, ORIGIN, API_URL, PLANTUML_SERVER_URL, ...),
 * except ORIGIN defaults to `http://HOST:PORT` here (the stock entrypoint would otherwise 403
 * plain-HTTP POSTs through the CSRF hook — see the note below), plus:
 *   BROTLI_QUALITY  0-11, default 5 (near-max ratio at a fraction of the CPU of quality 11)
 *   GZIP_LEVEL      0-9, default 6
 */
import http from "node:http";
import process from "node:process";
import zlib from "node:zlib";

const HOST = process.env.HOST || "127.0.0.1";
const PORT = Number(process.env.PORT || 3000);

// adapter-node derives the request origin as `https://<host>` when ORIGIN is unset, which makes
// the BFF's CSRF hook (hooks.server.ts compares the Origin header against event.url.origin) 403
// every same-origin http:// POST (login, search, save, feedback). Default ORIGIN to the actual
// bind address so a bare local run works; deployments set ORIGIN explicitly (see compose.yaml),
// and `||=` keeps that value untouched. Must happen BEFORE the build is imported: the adapter
// reads the env at module load, so the import is dynamic (static imports hoist).
process.env.ORIGIN ||= `http://${HOST}:${PORT}`;

const { handler } = await import("../build/handler.js");

const BROTLI_QUALITY = Number(process.env.BROTLI_QUALITY ?? 5);
const GZIP_LEVEL = Number(process.env.GZIP_LEVEL ?? 6);

// Text-ish responses worth compressing; everything else (images, fonts, woff2, ...) is either
// already compressed or not worth the CPU.
const COMPRESSIBLE =
  /^(?:text\/(?:html|css|plain|javascript)|application\/(?:json|javascript|xml|xhtml\+xml)|image\/svg\+xml)(?:\s*;|$)/;

/**
 * Best encoding for the request's Accept-Encoding and the response's Content-Type, or null.
 * Honours q-values; `br` wins ties (it is the smaller of the two in practice).
 * @param {string} acceptEncoding
 * @param {string | undefined} contentType
 * @returns {"br" | "gzip" | null}
 */
function pickEncoding(acceptEncoding, contentType) {
  if (!contentType || !COMPRESSIBLE.test(contentType.toLowerCase()))
    return null;
  let br = 0;
  let gzip = 0;
  for (const item of acceptEncoding.split(",")) {
    const [token, ...params] = item.split(";");
    let q = 1;
    for (const param of params) {
      const [key, value] = param.split("=");
      if (key?.trim() === "q") {
        const parsed = Number(value);
        q = Number.isFinite(parsed) ? parsed : 0;
      }
    }
    if (q <= 0) continue;
    const name = token.trim().toLowerCase();
    if (name === "br") br = Math.max(br, q);
    else if (name === "gzip") gzip = Math.max(gzip, q);
  }
  if (br > 0 && br >= gzip) return "br";
  if (gzip > 0) return "gzip";
  return null;
}

/**
 * @param {Buffer} buffer
 * @param {"br" | "gzip"} encoding
 * @returns {Buffer}
 */
function compress(buffer, encoding) {
  if (encoding === "br") {
    return zlib.brotliCompressSync(buffer, {
      params: {
        [zlib.constants.BROTLI_PARAM_QUALITY]: BROTLI_QUALITY,
        [zlib.constants.BROTLI_PARAM_SIZE_HINT]: buffer.length,
      },
    });
  }
  return zlib.gzipSync(buffer, { level: GZIP_LEVEL });
}

const server = http.createServer((req, res) => {
  /** Mirrors polka's default 404 (the stock adapter-node entrypoint uses polka). */
  const notFound = () => {
    if (!res.headersSent) {
      res.statusCode = 404;
      res.end("404 Not Found");
    }
  };

  const url = req.url ?? "/";
  if (
    req.method === "HEAD" ||
    url.startsWith("/_app/") ||
    url.startsWith("/api/v1/") ||
    !req.headers["accept-encoding"]
  ) {
    handler(req, res, notFound);
    return;
  }

  // Buffer the response, then compress (or pass it through) once it is complete. SSR pages and
  // BFF JSON/SVG are small, so buffering costs a few milliseconds and keeps the wrapper simple
  // and safe; the streaming routes are excluded above.
  /** @type {Buffer[]} */
  const chunks = [];
  /** @type {unknown[] | null} */
  let headArgs = null;

  const originalWriteHead = res.writeHead.bind(res);
  const originalEnd = res.end.bind(res);

  // @ts-expect-error wrapping the Node response for buffering
  res.writeHead = (...args) => {
    headArgs = args;
    return res;
  };

  // @ts-expect-error wrapping the Node response for buffering
  res.write = (chunk, encodingOrCallback, callback) => {
    if (chunk && chunk.length > 0) {
      const encoding =
        typeof encodingOrCallback === "string" ? encodingOrCallback : undefined;
      chunks.push(
        Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, encoding),
      );
    }
    const cb =
      typeof encodingOrCallback === "function" ? encodingOrCallback : callback;
    if (cb) queueMicrotask(cb);
    return true; // no backpressure needed: everything is buffered anyway
  };

  // @ts-expect-error wrapping the Node response for buffering
  res.end = (chunk, encodingOrCallback, callback) => {
    if (chunk && chunk.length > 0) {
      const encoding =
        typeof encodingOrCallback === "string" ? encodingOrCallback : undefined;
      chunks.push(
        Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, encoding),
      );
    }
    const cb =
      typeof encodingOrCallback === "function" ? encodingOrCallback : callback;
    try {
      finish();
    } catch (error) {
      console.error(error);
      if (!res.destroyed) res.destroy();
    } finally {
      if (cb) queueMicrotask(cb);
    }
  };

  /** Collects the buffered response, compresses it when worthwhile, sends it. */
  function finish() {
    if (res.destroyed || res.writableEnded) return;

    // Headers: whatever the handler set via setHeader, overridden by the writeHead arguments
    // (kit's setResponse sets headers via setHeader and calls writeHead with the status only;
    // a failed getRequest answers with `res.statusCode = 400; res.end(...)`).
    /** @type {Map<string, string | string[] | number>} */
    const headers = new Map();
    for (const [name, value] of Object.entries(res.getHeaders())) {
      headers.set(name, value);
    }
    if (headArgs) {
      const [, second, third] = headArgs;
      const fromArgs =
        typeof second === "object" && second !== null
          ? second
          : typeof third === "object" && third !== null
            ? third
            : null;
      if (fromArgs) {
        for (const [name, value] of Object.entries(fromArgs)) {
          headers.set(name.toLowerCase(), value);
        }
      }
    }
    const status = headArgs ? Number(headArgs[0]) : res.statusCode;

    const body = Buffer.concat(chunks);
    // Error pages (4xx/5xx) are text too and benefit from compression; only the
    // bodyless statuses are skipped.
    const encoding =
      status >= 200 &&
      status !== 204 &&
      status !== 304 &&
      !headers.has("content-encoding")
        ? pickEncoding(
            req.headers["accept-encoding"],
            headers.get("content-type"),
          )
        : null;

    // Keep caches honest about the negotiated representation.
    const vary = headers.get("vary");
    headers.set("vary", vary ? `${vary}, Accept-Encoding` : "Accept-Encoding");

    if (encoding) {
      const out = compress(body, encoding);
      headers.set("content-encoding", encoding);
      headers.set("content-length", String(out.length));
      originalWriteHead(status, Object.fromEntries(headers));
      originalEnd(out);
    } else {
      originalWriteHead(status, Object.fromEntries(headers));
      originalEnd(body);
    }
  }

  try {
    handler(req, res, notFound);
  } catch (error) {
    console.error(error);
    if (!res.destroyed) res.destroy();
  }
});

server.listen(PORT, HOST, () => {
  console.log(
    `CompoGen web (production, dynamic gzip/brotli) listening on http://${HOST}:${PORT}`,
  );
});
