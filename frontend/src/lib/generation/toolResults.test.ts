import { describe, expect, it } from "vitest";
import { toolView } from "./toolResults";
import type { MetricsCatalog } from "$lib/api/schema";

const catalog = {
  metrics: [{ id: "embedding_spec", family: "semantic", mode: "intrinsic" }],
  default_heuristics: [],
} as unknown as MetricsCatalog;

describe("agent tool results (M4)", () => {
  it("maps search hits, evaluations and metric lists by kind", () => {
    const search = toolView(
      {
        ok: true,
        kind: "search_results",
        hits: [{ item_id: "a", score: 0.5 }],
      },
      null,
    );
    expect(search?.kind === "search_results" && search.hits[0].item_id).toBe(
      "a",
    );

    const evaluation = toolView(
      {
        ok: true,
        kind: "evaluation",
        results: [
          {
            metric: "embedding_spec",
            status: "ok",
            value: 0.4,
            threshold: 0.7,
            passed: false,
            calibration: "stale",
            note: "Recalibrate",
          },
          {
            metric: "heuristics",
            status: "ok",
            heuristics: [
              { name: "density", value: 0.2, direction: "lower_better" },
            ],
          },
        ],
        ignored_metrics: [
          { metric: "codebleu", reason: "needs a reference diagram" },
        ],
      },
      catalog,
    );
    expect(evaluation?.kind).toBe("evaluation");
    if (evaluation?.kind !== "evaluation") return;
    const [spec, heur] = evaluation.report.results;
    expect(spec).toMatchObject({
      family: "semantic",
      raw_value: 0.4,
      decision: false,
      calibration_status: "stale",
      calibration_reason: "Recalibrate",
    });
    expect(heur.heuristics?.[0]).toMatchObject({ name: "density", value: 0.2 });
    expect(evaluation.ignored).toEqual(["codebleu: needs a reference diagram"]);

    expect(
      toolView(
        { ok: true, kind: "metrics", metrics: [{ id: "syntax" }], note: "n" },
        null,
      )?.kind,
    ).toBe("metrics");
  });

  it("falls back to the generic view for failures and unknown shapes", () => {
    expect(toolView({ ok: false, error: "x" }, null)).toBeNull();
    expect(toolView({ ok: true, is_valid: true }, null)).toBeNull();
  });
});
