import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installStorages, type MemoryStorage } from "$lib/test/storage";
import {
  setEvaluateHandoff,
  setEvaluationSnapshotHandoff,
  setGenerateSnapshotHandoff,
  takeEvaluateHandoff,
  takeEvaluationSnapshotHandoff,
  takeGenerateSnapshotHandoff,
} from "./handoff";

vi.mock("$app/environment", () => ({ browser: true }));

const KEY = "compogen.handoff.evaluate";
const SNAPSHOT_KEY = "compogen.handoff.generate-snapshot";
const EVAL_SNAPSHOT_KEY = "compogen.handoff.evaluate-snapshot";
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

describe("Evaluation snapshot handoff (D2)", () => {
  const handoff = {
    evaluation: {
      id: "e-1",
      created_at: "2026-12-01T10:00:00Z",
      report: { request: { candidate: "c" }, results: [] },
    },
    savedId: "e-1",
    label: "Saved evaluation by alice",
  };

  it("is taken exactly once", () => {
    setEvaluationSnapshotHandoff(handoff as never);
    expect(takeEvaluationSnapshotHandoff()).toEqual(handoff);
    expect(takeEvaluationSnapshotHandoff()).toBeNull();
  });

  it("lives next to the other handoffs, not inside them", () => {
    setEvaluateHandoff({
      specification: "spec",
      candidate: "c",
      sourceItemId: null,
      generationId: null,
    });
    setGenerateSnapshotHandoff({
      record: { id: "g-1" },
      savedId: null,
      label: "g",
    } as never);
    setEvaluationSnapshotHandoff(handoff as never);
    expect(takeEvaluateHandoff()).toMatchObject({ specification: "spec" });
    expect(takeGenerateSnapshotHandoff()).toMatchObject({ label: "g" });
    expect(takeEvaluationSnapshotHandoff()).toEqual(handoff);
    expect(storage.session.getItem(EVAL_SNAPSHOT_KEY)).toBeNull();
  });

  it("a corrupt entry yields null and is cleared", () => {
    storage.session.setItem(EVAL_SNAPSHOT_KEY, "{broken");
    expect(takeEvaluationSnapshotHandoff()).toBeNull();
    expect(storage.session.getItem(EVAL_SNAPSHOT_KEY)).toBeNull();
  });
});
