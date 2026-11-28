import type { MetricResult } from "$lib/api/schema";

/** How a metric result with a stale calibration is presented (backend/docs/m3_evaluation.md). */
export interface StaleNotice {
  /** Label of the decision column: the judge's own verdict, or the raw score, uncalibrated. */
  label: string;
  /** Visible explanation: why the calibration is stale and that recalibration is needed. */
  note: string;
}

/**
 * Stale calibration: no threshold / π are reported. An LLM judge still returns its own yes/no verdict and
 * other metrics their raw score; both must read as uncalibrated. Returns null for non-stale results.
 */
export function staleNotice(r: MetricResult): StaleNotice | null {
  if (r.status !== "ok" || r.calibration_status !== "stale") return null;
  const reason =
    r.calibration_reason?.trim() ||
    "the calibration no longer matches the model or dataset";
  const verdict = r.decision !== null && r.decision !== undefined;
  return {
    label: verdict
      ? "uncalibrated verdict (stale calibration)"
      : "uncalibrated score (stale calibration)",
    note:
      `Stale calibration: ${reason}. ` +
      (verdict
        ? "The verdict is the judge's own answer, without calibrated rates (no π)."
        : "The raw score is shown without a threshold or π.") +
      " Recalibration is needed.",
  };
}
