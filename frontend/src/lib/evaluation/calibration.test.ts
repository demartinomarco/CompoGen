import { describe, expect, it } from "vitest";
import type { MetricResult } from "$lib/api/schema";
import { staleNotice } from "./calibration";

const base = {
  metric: "llm_judge_spec",
  family: "semantic",
  mode: "intrinsic",
  status: "ok",
} as MetricResult;

describe("staleNotice", () => {
  it("labels a stale judge verdict as uncalibrated, with the reason", () => {
    const n = staleNotice({
      ...base,
      decision: true,
      calibration_status: "stale",
      calibration_reason: "served model changed",
    });
    expect(n?.label).toBe("uncalibrated verdict (stale calibration)");
    expect(n?.note).toContain("served model changed");
    expect(n?.note).toContain("Recalibration is needed");
  });

  it("labels a stale raw score as uncalibrated", () => {
    const n = staleNotice({
      ...base,
      metric: "embedding_spec",
      raw_value: 0.71,
      decision: null,
      calibration_status: "stale",
    });
    expect(n?.label).toBe("uncalibrated score (stale calibration)");
  });

  it("ignores calibrated and failed results", () => {
    expect(
      staleNotice({
        ...base,
        calibration_status: "calibrated",
        decision: true,
      }),
    ).toBeNull();
    expect(
      staleNotice({ ...base, status: "error", calibration_status: "stale" }),
    ).toBeNull();
  });
});
