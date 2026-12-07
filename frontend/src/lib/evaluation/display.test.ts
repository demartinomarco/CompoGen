import { describe, expect, it } from "vitest";
import { booleanOutcome, isBooleanMetric } from "./display";

describe("boolean metrics (E3)", () => {
  it("syntax and the LLM judges are boolean; scores are not", () => {
    expect(isBooleanMetric("syntax")).toBe(true);
    expect(isBooleanMetric("llm_judge_spec")).toBe(true);
    expect(isBooleanMetric("llm_judge_reference")).toBe(true);
    expect(isBooleanMetric("embedding_spec")).toBe(false);
    expect(isBooleanMetric("graph_similarity")).toBe(false);
  });

  it("uses the decision, else the raw 1/0 value", () => {
    expect(
      booleanOutcome({ metric: "syntax", decision: true, raw_value: 1 }),
    ).toEqual({ value: true, label: "Valid syntax" });
    expect(
      booleanOutcome({ metric: "syntax", decision: false, raw_value: 0 }),
    ).toEqual({ value: false, label: "Invalid syntax" });
    // Stale calibration: no decision, the judge's label is still in raw_value.
    expect(
      booleanOutcome({
        metric: "llm_judge_spec",
        decision: null,
        raw_value: 1,
      }),
    ).toEqual({ value: true, label: "Judged correct" });
    expect(
      booleanOutcome({
        metric: "llm_judge_reference",
        decision: null,
        raw_value: null,
      }),
    ).toEqual({ value: null, label: "No verdict" });
  });
});
