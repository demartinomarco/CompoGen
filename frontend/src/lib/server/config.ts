/**
 * Server-side configuration (read at runtime, so the adapter-node image is configured by env vars).
 *
 *   API_URL              gateway base URL (e.g. http://api:8000). DIAGRAM_API_URL is the legacy fallback.
 *   MOCK_API             1/true: serve the built-in mock gateway; 0/false: never mock.
 *                        Unset: mock in `npm run dev` when no gateway URL is configured.
 *   PLANTUML_SERVER_URL  plantuml/plantuml-server base URL (e.g. http://plantuml:8080) for the Image view.
 *   SESSION_COOKIE_SECURE  1 to force the Secure flag on the session cookie (default: on in production).
 */
import { env } from "$env/dynamic/private";
import { dev } from "$app/environment";

const LEGACY_SUFFIX = /\/v1\/diagrams\/generate\/?$/;

export function apiBaseUrl(): string | null {
  const raw = (env.API_URL || env.DIAGRAM_API_URL || "").trim();
  if (!raw) return null;
  return raw.replace(LEGACY_SUFFIX, "").replace(/\/+$/, "");
}

function flag(value: string | undefined): boolean | null {
  if (value === undefined || value === "") return null;
  return ["1", "true", "yes", "on"].includes(value.toLowerCase());
}

export function mockEnabled(): boolean {
  const explicit = flag(env.MOCK_API);
  if (explicit !== null) return explicit;
  return dev && apiBaseUrl() === null;
}

export function plantumlServerUrl(): string | null {
  const raw = (env.PLANTUML_SERVER_URL || "").trim();
  return raw ? raw.replace(/\/+$/, "") : null;
}

export function secureCookies(): boolean {
  const explicit = flag(env.SESSION_COOKIE_SECURE);
  return explicit ?? !dev;
}
