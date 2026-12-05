import { describe, expect, it } from "vitest";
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
