import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installStorages, type MemoryStorage } from "$lib/test/storage";
import {
  setEvaluateHandoff,
  setGenerateSnapshotHandoff,
  takeEvaluateHandoff,
  takeGenerateSnapshotHandoff,
} from "./handoff";

vi.mock("$app/environment", () => ({ browser: true }));

const KEY = "compogen.handoff.evaluate";
const SNAPSHOT_KEY = "compogen.handoff.generate-snapshot";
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

describe("Generate snapshot handoff (D1)", () => {
  const handoff = {
    record: { id: "g-1", config: { specification: "s" }, diagram: "d" },
    savedId: "g-1",
    label: "Saved generation 's' by alice",
  };

  it("is taken exactly once", () => {
    setGenerateSnapshotHandoff(handoff as never);
    expect(takeGenerateSnapshotHandoff()).toEqual(handoff);
    expect(takeGenerateSnapshotHandoff()).toBeNull();
  });

  it("lives next to the evaluate handoff, not inside it", () => {
    setEvaluateHandoff({
      specification: "spec",
      candidate: "c",
      sourceItemId: null,
      generationId: null,
    });
    setGenerateSnapshotHandoff(handoff as never);
    expect(takeEvaluateHandoff()).toMatchObject({ specification: "spec" });
    expect(takeGenerateSnapshotHandoff()).toEqual(handoff);
    expect(storage.session.getItem(SNAPSHOT_KEY)).toBeNull();
  });

  it("a corrupt entry yields null and is cleared", () => {
    storage.session.setItem(SNAPSHOT_KEY, "{broken");
    expect(takeGenerateSnapshotHandoff()).toBeNull();
    expect(storage.session.getItem(SNAPSHOT_KEY)).toBeNull();
  });
});
