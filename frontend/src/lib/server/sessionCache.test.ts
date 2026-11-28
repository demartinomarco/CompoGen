import { describe, expect, it } from "vitest";
import type { SessionInfo } from "$lib/api/schema";
import {
  SESSION_CACHE_TTL_MS,
  cacheSession,
  cachedSession,
  forgetSession,
} from "./sessionCache";

const session = { user: { username: "ada" } } as unknown as SessionInfo;

describe("session cache", () => {
  it("returns a cached session until it expires", () => {
    cacheSession("t1", session, 1000);
    expect(cachedSession("t1", 1000 + SESSION_CACHE_TTL_MS - 1)).toBe(session);
    expect(cachedSession("t1", 1000 + SESSION_CACHE_TTL_MS)).toBeNull();
  });

  it("forgets a session explicitly (logout, password change)", () => {
    cacheSession("t2", session);
    forgetSession("t2");
    expect(cachedSession("t2")).toBeNull();
  });
});
