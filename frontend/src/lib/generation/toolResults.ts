/**
 * Structured agent tool results (PLAN M4): the MCP tools return compact dicts with a `kind`
 * (`search_results` / `evaluation` / `metrics`, see backend/docs/m4_mcp.md). These helpers turn them into
 * the shapes the UI components already render (search hit list, MetricReport).
 */
import type {
  EvaluationReport,
  MetricResult,
  MetricsCatalog,
} from "$lib/api/schema";

export type ToolHit = {
  item_id?: string;
  diagram_id?: string | null;
  dataset?: string | null;
  title?: string | null;
  score?: number | null;
  snippet?: string | null;
  specification?: string | null;
  diagram?: string | null;
};

export type ToolMetric = {
  id: string;
  name?: string | null;
  mode?: string | null;
  needs_reference?: boolean | null;
  description?: string | null;
};

type CompactResult = {
  metric: string;
  status?: string;
  value?: number;
  threshold?: number;
  passed?: boolean;
  calibration?: string;
  note?: string;
  heuristics?: { name: string; value?: number | null; direction?: string }[];
};

export type ToolView =
  | { kind: "search_results"; hits: ToolHit[] }
  | { kind: "evaluation"; report: EvaluationReport; ignored: string[] }
  | { kind: "metrics"; metrics: ToolMetric[]; note: string | null }
  | null;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** A compact `evaluate_diagram` result as a MetricReport-compatible report (stale/provisional kept). */
export function toEvaluationReport(
  results: CompactResult[],
  catalog: MetricsCatalog | null,
): EvaluationReport {
  return {
    request: { candidate: "", heuristics: "default" },
    results: results.map((r): MetricResult => {
      const info = catalog?.metrics.find((m) => m.id === r.metric);
      const status = (
        ["ok", "skipped", "error"].includes(r.status ?? "") ? r.status : "ok"
      ) as MetricResult["status"];
      return {
        metric: r.metric as MetricResult["metric"],
        family: info?.family ?? "syntactic",
        mode: info?.mode ?? "intrinsic",
        status,
        raw_value: r.value ?? null,
        threshold: r.threshold ?? null,
        decision: r.passed ?? null,
        provisional: r.calibration === "provisional",
        calibration_status:
          r.calibration === "stale" || r.calibration === "provisional"
            ? r.calibration
            : null,
        calibration_reason: r.calibration ? (r.note ?? null) : null,
        error: status === "error" ? (r.note ?? null) : null,
        heuristics: r.heuristics?.map((h) => ({
          name: h.name,
          value: h.value ?? null,
          direction: (h.direction ?? null) as
            | "higher_better"
            | "lower_better"
            | "neutral"
            | null,
        })),
      };
    }),
  };
}

/** The structured view of a tool result, or null for the generic JSON fallback. */
export function toolView(
  response: unknown,
  catalog: MetricsCatalog | null,
): ToolView {
  if (!isRecord(response) || response.ok !== true) return null;
  if (response.kind === "search_results" && Array.isArray(response.hits)) {
    return { kind: "search_results", hits: response.hits as ToolHit[] };
  }
  if (response.kind === "evaluation" && Array.isArray(response.results)) {
    const ignored = Array.isArray(response.ignored_metrics)
      ? response.ignored_metrics.map((i) =>
          isRecord(i) ? `${i.metric}: ${i.reason}` : String(i),
        )
      : [];
    return {
      kind: "evaluation",
      report: toEvaluationReport(response.results as CompactResult[], catalog),
      ignored,
    };
  }
  if (response.kind === "metrics" && Array.isArray(response.metrics)) {
    return {
      kind: "metrics",
      metrics: response.metrics as ToolMetric[],
      note: typeof response.note === "string" ? response.note : null,
    };
  }
  return null;
}
