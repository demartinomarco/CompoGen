/**
 * Short-lived per-session cache of `/v1/auth/me` (one gateway round-trip per page or proxy request
 * otherwise). Only the UI's view of the session is cached: every proxied call still sends the token and
 * the gateway enforces authorization, so an admin change shows up in the UI within `SESSION_CACHE_TTL_MS`.
 */
import { createHash } from "node:crypto";
import type { SessionInfo } from "$lib/api/schema";

export const SESSION_CACHE_TTL_MS = 30_000;
const MAX_ENTRIES = 1000;

const cache = new Map<string, { session: SessionInfo; expires: number }>();

const key = (token: string) => createHash("sha256").update(token).digest("hex");

export function cachedSession(
  token: string,
  now = Date.now(),
): SessionInfo | null {
  const k = key(token);
  const entry = cache.get(k);
  if (!entry) return null;
  if (entry.expires <= now) {
    cache.delete(k);
    return null;
  }
  return entry.session;
}

export function cacheSession(
  token: string,
  session: SessionInfo,
  now = Date.now(),
) {
  const k = key(token);
  cache.delete(k);
  while (cache.size >= MAX_ENTRIES) {
    const oldest = cache.keys().next().value;
    if (oldest === undefined) break;
    cache.delete(oldest);
  }
  cache.set(k, { session, expires: now + SESSION_CACHE_TTL_MS });
}

export function forgetSession(token: string | null | undefined) {
  if (token) cache.delete(key(token));
}
