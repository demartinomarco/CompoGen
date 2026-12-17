import { afterEach, describe, expect, it, vi } from "vitest";
import { uniqueId } from "./id";

describe("uniqueId", () => {
  it("returns a non-empty string", () => {
    expect(uniqueId().length).toBeGreaterThan(0);
  });

  it("returns distinct ids", () => {
    const ids = new Set(Array.from({ length: 100 }, () => uniqueId()));
    expect(ids.size).toBe(100);
  });
});

describe("uniqueId without crypto.randomUUID (plain-HTTP origins)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("falls back to a time+random id", () => {
    vi.stubGlobal("crypto", {});
    const ids = new Set(Array.from({ length: 100 }, () => uniqueId()));
    expect(ids.size).toBe(100);
    for (const id of ids) expect(id).toMatch(/^[0-9a-z]+-[0-9a-z]+$/);
  });

  it("works without any crypto global", () => {
    vi.stubGlobal("crypto", undefined);
    expect(uniqueId().length).toBeGreaterThan(0);
  });
});
