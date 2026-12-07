import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installStorages, type MemoryStorage } from "$lib/test/storage";
import { setEvaluateHandoff, takeEvaluateHandoff } from "./handoff";

vi.mock("$app/environment", () => ({ browser: true }));

const KEY = "compogen.handoff.evaluate";
let storage: { session: MemoryStorage };

beforeEach(() => {
  storage = installStorages();
});
afterEach(() => vi.unstubAllGlobals());

describe("Evaluate handoff", () => {
  it("is taken exactly once", () => {
    const handoff = {
      specification: "s",
      candidate: "c",
      sourceItemId: "i",
      referenceDiagramId: "v1_base",
      generationId: null,
    };
    setEvaluateHandoff(handoff);
    expect(takeEvaluateHandoff()).toEqual(handoff);
    expect(takeEvaluateHandoff()).toBeNull();
  });

  it("stays out of the URL (sessionStorage only)", () => {
    setEvaluateHandoff({
      specification: "long spec",
      candidate: "c",
      sourceItemId: null,
      generationId: null,
    });
    expect(storage.session.getItem(KEY)).toContain("long spec");
  });

  it("a corrupt entry yields null and is cleared", () => {
    storage.session.setItem(KEY, "{broken");
    expect(takeEvaluateHandoff()).toBeNull();
    expect(storage.session.getItem(KEY)).toBeNull();
  });
});
