/**
 * Hands state between pages (Generate → Evaluate, Data → Evaluate) through sessionStorage, so it
 * survives the navigation and a reload but stays out of the URL (specs can be long).
 */
import { browser } from "$app/environment";

export type EvaluateHandoff = {
  specification: string;
  candidate: string;
  sourceItemId: string | null;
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
