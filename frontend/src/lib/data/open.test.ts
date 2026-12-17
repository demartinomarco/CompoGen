/**
 * /data snapshot-open builders (D7–D10): banner labels and the snapshot
 * adapters (generation `config ?? resolved_config`, evaluation report
 * rebuild, search snapshot pass-through).
 */
import { describe, expect, it } from "vitest";
import { formatDateTime } from "../datetime";
import {
  adminEvaluationLabel,
  adminGenerationLabel,
  evaluationFromSnapshot,
  ownEvaluationLabel,
  ownGenerationLabel,
  recordFromGenerationSnapshot,
  searchFeedbackLabel,
  searchSnapshotFromFeedback,
  snapshotLabel,
  snapshotSpecification,
  when,
} from "./open";

describe("open: labels", () => {
  it("formats timestamps, falling back to the raw string", () => {
    expect(when("not-a-date")).toBe("not-a-date");
    expect(when("2026-12-01T10:00:00Z")).toContain("2026");
  });

  it("the user's own items use the saved name / the date", () => {
    expect(ownGenerationLabel("Shop")).toBe("Shop");
    expect(ownGenerationLabel("  ")).toBe("Saved generation");
    expect(ownGenerationLabel(null)).toBe("Saved generation");
    expect(ownEvaluationLabel("2026-12-01T10:00:00Z")).toContain(
      "Saved evaluation ·",
    );
  });

  it("admin labels carry the owner and the date", () => {
    expect(
      adminGenerationLabel("Shop", "alice", "2026-12-01T10:00:00Z"),
    ).toMatchInlineSnapshot(
      `"Saved generation 'Shop' by alice · ${formatDateTime("2026-12-01T10:00:00Z", true)}"`,
    );
    expect(adminGenerationLabel(null, "bob", "x")).toContain("unnamed' by bob");
    expect(adminEvaluationLabel("alice", "2026-12-01T10:00:00Z")).toMatch(
      /^Saved evaluation by alice · /,
    );
    expect(snapshotLabel("alice", "2026-12-01T10:00:00Z")).toMatch(
      /^Feedback snapshot · alice · /,
    );
    expect(searchFeedbackLabel("alice", "2026-12-01T10:00:00Z")).toMatch(
      /^search feedback by alice · /,
    );
  });
});

describe("open: recordFromGenerationSnapshot (D8)", () => {
  const row = { id: "row-1", created_at: "2026-12-02T00:00:00Z" };
  const config = { specification: "s", model: { model: "m" } };

  it("reads the unsaved shape {id, config, diagram, best_effort}", () => {
    const record = recordFromGenerationSnapshot(
      {
        id: "g-1",
        created_at: "2026-12-01T00:00:00Z",
        config,
        diagram: "d",
        best_effort: true,
      },
      row,
    );
    expect(record).toMatchObject({
      id: "g-1",
      created_at: "2026-12-01T00:00:00Z",
      config,
      diagram: "d",
      raw_output: "d",
      best_effort: true,
      trace: [],
    });
  });

  it("falls back to resolved_config (the FK-SET-NULL shape) and to the row", () => {
    const record = recordFromGenerationSnapshot(
      {
        resolved_config: config,
        diagram: "d2",
        model_snapshot: {},
        code_version: "v",
      },
      row,
    );
    expect(record).toMatchObject({
      id: "row-1",
      created_at: "2026-12-02T00:00:00Z",
      config,
      diagram: "d2",
      best_effort: false,
    });
  });

  it("yields null without a usable config or snapshot", () => {
    expect(recordFromGenerationSnapshot(null, row)).toBeNull();
    expect(recordFromGenerationSnapshot({ diagram: "d" }, row)).toBeNull();
    expect(recordFromGenerationSnapshot({ config: 42 }, row)).toBeNull();
  });
});

describe("open: snapshotSpecification (D8)", () => {
  it("reads the spec from either snapshot shape", () => {
    expect(snapshotSpecification({ config: { specification: "s" } })).toBe("s");
    expect(
      snapshotSpecification({ resolved_config: { specification: "r" } }),
    ).toBe("r");
    expect(
      snapshotSpecification({ config: { specification: " " } }),
    ).toBeNull();
    expect(snapshotSpecification(null)).toBeNull();
    expect(snapshotSpecification({})).toBeNull();
  });
});

describe("open: evaluationFromSnapshot (D9)", () => {
  it("rebuilds the SavedEvaluation from the full-report snapshot", () => {
    const report = { request: { candidate: "c" }, results: [] };
    expect(
      evaluationFromSnapshot({
        id: "f-1",
        created_at: "2026-12-01T00:00:00Z",
        snapshot: report,
      }),
    ).toEqual({
      id: "f-1",
      created_at: "2026-12-01T00:00:00Z",
      generation_id: null,
      report,
    });
  });

  it("yields null without a report request", () => {
    expect(
      evaluationFromSnapshot({ id: "f", created_at: "t", snapshot: null }),
    ).toBeNull();
    expect(
      evaluationFromSnapshot({
        id: "f",
        created_at: "t",
        snapshot: { results: [] },
      }),
    ).toBeNull();
  });
});

describe("open: searchSnapshotFromFeedback (D10)", () => {
  it("passes the S3 snapshot through", () => {
    const snap = { query: "q", results: [{ id: "a" }] };
    expect(searchSnapshotFromFeedback(snap)).toBe(snap);
  });

  it("yields null for anything but an object", () => {
    expect(searchSnapshotFromFeedback(null)).toBeNull();
    expect(searchSnapshotFromFeedback("x")).toBeNull();
    expect(searchSnapshotFromFeedback([1])).toBeNull();
  });
});
