/**
 * Hands state between pages (Generate → Evaluate, Data → Evaluate) and snapshot views
 * (Data/admin → Generate/Evaluate/Search, D1–D3) through sessionStorage, so it
 * survives the navigation and a reload but stays out of the URL (specs can be long).
 */
import { browser } from "$app/environment";
import type {
  GenerationRecord,
  QueryType,
  SavedEvaluation,
  SearchHit,
  SearchMode,
  SearchTarget,
} from "$lib/api/schema";

export type EvaluateHandoff = {
  specification: string;
  candidate: string;
  sourceItemId: string | null;
  /**
   * Reference diagram chosen at generation time (G8); absent on older
   * handoffs, where the Evaluate page falls back to its own resolution.
   */
  referenceDiagramId?: string | null;
  /** Saved generation id (links a saved evaluation to it, EvaluationSave.generation_id). */
  generationId: string | null;
  generationName?: string | null;
};

const KEY = "compogen.handoff.evaluate";

export function setEvaluateHandoff(value: EvaluateHandoff) {
  if (browser) sessionStorage.setItem(KEY, JSON.stringify(value));
}

/** Reads and clears the pending handoff. */
export function takeEvaluateHandoff(): EvaluateHandoff | null {
  if (!browser) return null;
  const raw = sessionStorage.getItem(KEY);
  sessionStorage.removeItem(KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as EvaluateHandoff;
  } catch {
    return null;
  }
}

const SNAPSHOT_KEY = "compogen.handoff.generate-snapshot";

export type GenerateSnapshotHandoff = {
  /** The full saved record: reopened as a finished result, without running anything. */
  record: GenerationRecord;
  /**
   * The saved id when the item belongs to the current user (Save then shows "Saved" and
   * feedback targets the saved row); `null` when an admin reopens someone else's item —
   * saving would create an admin-owned copy, a like the admin's own feedback row.
   */
  savedId: string | null;
  /** Banner label, e.g. "Saved generation 'Shop' by alice · 2026-12-01". */
  label: string;
};

export function setGenerateSnapshotHandoff(value: GenerateSnapshotHandoff) {
  if (browser) sessionStorage.setItem(SNAPSHOT_KEY, JSON.stringify(value));
}

/** Reads and clears the pending snapshot handoff (one-shot, like the evaluate one). */
export function takeGenerateSnapshotHandoff(): GenerateSnapshotHandoff | null {
  if (!browser) return null;
  const raw = sessionStorage.getItem(SNAPSHOT_KEY);
  sessionStorage.removeItem(SNAPSHOT_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as GenerateSnapshotHandoff;
  } catch {
    return null;
  }
}

const EVAL_SNAPSHOT_KEY = "compogen.handoff.evaluate-snapshot";

export type EvaluationSnapshotHandoff = {
  /** The full saved evaluation: reopened as a finished report, without running anything. */
  evaluation: SavedEvaluation;
  /**
   * The saved id when the item belongs to the current user (Save then shows "Saved" and
   * feedback targets the saved row); `null` when an admin reopens someone else's item —
   * saving would create an admin-owned copy, a like the admin's own feedback row.
   */
  savedId: string | null;
  /** Banner label, e.g. "Saved evaluation by alice · 2026-12-01". */
  label: string;
};

export function setEvaluationSnapshotHandoff(value: EvaluationSnapshotHandoff) {
  if (browser) sessionStorage.setItem(EVAL_SNAPSHOT_KEY, JSON.stringify(value));
}

/** Reads and clears the pending evaluation snapshot handoff (one-shot). */
export function takeEvaluationSnapshotHandoff(): EvaluationSnapshotHandoff | null {
  if (!browser) return null;
  const raw = sessionStorage.getItem(EVAL_SNAPSHOT_KEY);
  sessionStorage.removeItem(EVAL_SNAPSHOT_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as EvaluationSnapshotHandoff;
  } catch {
    return null;
  }
}

const SEARCH_SNAPSHOT_KEY = "compogen.handoff.search-snapshot";

/** One reduced result row of an S3 search-feedback snapshot. */
export type SearchSnapshotHit = {
  id: string;
  item_id: string;
  dataset: string;
  kind: SearchHit["kind"];
  title: string;
  score: number;
  rank?: number;
  snippet?: string | null;
  alternatives?: string[];
};

export type SearchSnapshotHandoff = {
  /** Search-feedback snapshot (S3 shape): settings + input + the results page. */
  snapshot: {
    query?: string;
    target?: SearchTarget;
    query_type?: QueryType;
    mode?: SearchMode;
    datasets?: string[] | null;
    page?: number;
    total?: number;
    page_size?: number;
    results?: SearchSnapshotHit[];
  };
  /** Banner label, e.g. "Search 'library' by alice · 2026-12-01". */
  label: string;
};

export function setSearchSnapshotHandoff(value: SearchSnapshotHandoff) {
  if (browser)
    sessionStorage.setItem(SEARCH_SNAPSHOT_KEY, JSON.stringify(value));
}

/** Reads and clears the pending search snapshot handoff (one-shot). */
export function takeSearchSnapshotHandoff(): SearchSnapshotHandoff | null {
  if (!browser) return null;
  const raw = sessionStorage.getItem(SEARCH_SNAPSHOT_KEY);
  sessionStorage.removeItem(SEARCH_SNAPSHOT_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as SearchSnapshotHandoff;
  } catch {
    return null;
  }
}
