/**
 * Builders and adapters for reopening saved/rated items in the workbenches
 * (D7–D10 on /data). Pure functions, so the handoff payloads and banner labels
 * are unit-testable without mounting the page; the page only wires them to
 * fetches, the handoff setters and the navigation.
 */
import type {
  EvaluationReport,
  Feedback,
  GenerationRecord,
  GenerationRequest,
  SavedEvaluation,
} from "$lib/api/schema";
import type { SearchSnapshotHandoff } from "$lib/stores/handoff";

/** A search-feedback row (D10) with the owner's username joined in server-side. */
export type SearchFeedbackRow = Feedback & { username: string };

/** ISO timestamp → locale date+time for banner labels (falls back to the raw string). */
export function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

// -- Labels --------------------------------------------------------------------------------

/** D7: the user's own saved generation — the saved name is the label. */
export function ownGenerationLabel(name: string | null | undefined): string {
  return name?.trim() || "Saved generation";
}

/** D7: the user's own saved evaluation. */
export function ownEvaluationLabel(createdAt: string): string {
  return `Saved evaluation · ${when(createdAt)}`;
}

/** D8: an admin reopening a saved generation (any user's, including their own). */
export function adminGenerationLabel(
  name: string | null | undefined,
  username: string,
  createdAt: string,
): string {
  return `Saved generation '${name?.trim() || "unnamed"}' by ${username} · ${when(createdAt)}`;
}

/** D8/D9: a row that only exists as feedback (its content came from the snapshot). */
export function snapshotLabel(username: string, createdAt: string): string {
  return `Feedback snapshot · ${username} · ${when(createdAt)}`;
}

/** D9: an admin reopening a saved evaluation. */
export function adminEvaluationLabel(
  username: string,
  createdAt: string,
): string {
  return `Saved evaluation by ${username} · ${when(createdAt)}`;
}

/** D10: a rated search (the banner reads "Viewing snapshot: …"). */
export function searchFeedbackLabel(
  username: string,
  createdAt: string,
): string {
  return `search feedback by ${username} · ${when(createdAt)}`;
}

// -- Adapters -------------------------------------------------------------------------------

/**
 * D8: a generation-feedback snapshot into a workbench record, so the Generate
 * snapshot view can reopen it. Two shapes exist: unsaved feedback carries
 * `{id, config, diagram, best_effort}`; after the saved row was deleted the FK
 * (ON DELETE SET NULL) leaves the feedback linked-off with
 * `{resolved_config, model_snapshot, diagram, code_version}` — hence
 * `config ?? resolved_config`. `row` supplies the id/date the snapshot lacks.
 */
export function recordFromGenerationSnapshot(
  snapshot: unknown,
  row: { id: string; created_at: string },
): GenerationRecord | null {
  const s = snapshot as {
    id?: string | null;
    created_at?: string | null;
    config?: GenerationRequest;
    resolved_config?: GenerationRequest;
    diagram?: string | null;
    best_effort?: boolean;
  } | null;
  const config = s?.config ?? s?.resolved_config;
  if (!s || !config || typeof config !== "object") return null;
  return {
    id: s.id ?? row.id,
    created_at: s.created_at ?? row.created_at,
    config,
    trace: [],
    diagram: s.diagram ?? null,
    raw_output: s.diagram ?? null,
    best_effort: Boolean(s.best_effort),
  };
}

/**
 * D8: the spec text of a generation-feedback snapshot — the "name/spec
 * summary" column for rows without a saved name. Handles both snapshot
 * shapes (`config` / `resolved_config`).
 */
export function snapshotSpecification(snapshot: unknown): string | null {
  const s = snapshot as {
    config?: { specification?: unknown };
    resolved_config?: { specification?: unknown };
  } | null;
  const spec = s?.config?.specification ?? s?.resolved_config?.specification;
  return typeof spec === "string" && spec.trim() ? spec : null;
}

/**
 * D9: an unsaved evaluation-feedback row carries the full report in its
 * snapshot — rebuild the SavedEvaluation the Evaluate snapshot view expects.
 */
export function evaluationFromSnapshot(row: {
  id: string;
  created_at: string;
  snapshot?: unknown;
}): SavedEvaluation | null {
  const report = row.snapshot as EvaluationReport | null;
  if (!report || typeof report !== "object" || !report.request) return null;
  return {
    id: row.id,
    created_at: row.created_at,
    generation_id: null,
    report,
  };
}

/**
 * D10: the search-feedback row's snapshot (S3 shape: settings + input + the
 * results page) passes through to the SearchSnapshotHandoff as-is.
 */
export function searchSnapshotFromFeedback(
  snapshot: unknown,
): SearchSnapshotHandoff["snapshot"] | null {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot))
    return null;
  return snapshot as SearchSnapshotHandoff["snapshot"];
}
