/**
 * E3: display helpers for the metric report. Syntax and the LLM judges are boolean metrics: their
 * outcome is a yes/no verdict, shown as a tick or a cross rather than a raw value and threshold.
 */
import type { MetricResult } from "$lib/api/schema";

export const BOOLEAN_METRICS: readonly string[] = [
  "syntax",
  "llm_judge_spec",
  "llm_judge_reference",
];

export function isBooleanMetric(metric: string): boolean {
  return BOOLEAN_METRICS.includes(metric);
}

const LABELS: Record<string, [yes: string, no: string]> = {
  syntax: ["Valid syntax", "Invalid syntax"],
  llm_judge_spec: ["Judged correct", "Judged incorrect"],
  llm_judge_reference: ["Judged correct", "Judged incorrect"],
};

/** The verdict of a boolean metric: the decision, else the raw value (1 = yes, 0 = no). */
export function booleanOutcome(
  r: Pick<MetricResult, "metric" | "decision" | "raw_value">,
): {
  value: boolean | null;
  label: string;
} {
  const value = r.decision ?? (r.raw_value == null ? null : r.raw_value >= 0.5);
  const [yes, no] = LABELS[r.metric] ?? ["Yes", "No"];
  return { value, label: value === null ? "No verdict" : value ? yes : no };
}
