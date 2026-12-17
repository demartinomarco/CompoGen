/**
 * A unique id for client-side snapshot keys. `crypto.randomUUID` is only
 * exposed in secure contexts (HTTPS or localhost/127.0.0.1), so plain-HTTP
 * origins (e.g. a Tailscale IP) need a fallback.
 */
export function uniqueId(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
