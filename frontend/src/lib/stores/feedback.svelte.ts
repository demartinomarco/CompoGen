/**
 * The current user's feedback (thumbs up/down per target id), loaded once per session from
 * `GET /v1/feedback` so feedback buttons can restore a rating that was given earlier — after a
 * reload, a tab switch, a new search, or navigating back to the Data page. Updated when a
 * feedback is sent successfully, so the button reflects it immediately.
 *
 * The server keeps one row per user and target (it upserts), so the map never grows with
 * duplicates; after a save moves a row onto the saved id, the old (record/report) id entry
 * still resolves the same like until the next load.
 */
import { api, unwrap } from "$lib/api/client";
import type { FeedbackRating } from "$lib/api/schema";
import { SvelteMap } from "svelte/reactivity";

const PAGE_SIZE = 100;
/** Safety bound for the pagination loop (100 × 50 feedback rows is far beyond any session). */
const MAX_PAGES = 50;

const ratings = new SvelteMap<string, FeedbackRating>();
/** User id whose feedback is loaded; `undefined` = not loaded yet, `null` = anonymous. */
let loadedFor: string | null | undefined;

export const feedbackState = {
  /** The rating the user gave target `id` (this session or an earlier one), if any. */
  ratingFor(id: string): FeedbackRating | null {
    return ratings.get(id) ?? null;
  },

  /** Remembers a rating the user just sent (keyed by the id the client sent). */
  remember(id: string, rating: FeedbackRating) {
    ratings.set(id, rating);
  },

  /** Forgets a rating the user just withdrew (the server row is gone). */
  forget(id: string) {
    ratings.delete(id);
  },

  /**
   * Loads the feedback of `userId` once (concurrent callers share the load); anonymous
   * sessions clear the map. Callers may invoke this from every button — it is idempotent.
   */
  async load(userId: string | null | undefined) {
    if (loadedFor === userId) return;
    if (userId == null) {
      ratings.clear();
      loadedFor = null;
      return;
    }
    loadedFor = userId;
    ratings.clear();
    try {
      for (let page = 1; page <= MAX_PAGES; page++) {
        const rows = unwrap(
          await api.GET("/v1/feedback", {
            params: { query: { page, page_size: PAGE_SIZE } },
          }),
        );
        for (const row of rows) ratings.set(row.target_id, row.rating);
        if (rows.length < PAGE_SIZE) break;
      }
    } catch {
      // A failed load must not wedge the buttons: let the next mount retry.
      loadedFor = undefined;
    }
  },
};
