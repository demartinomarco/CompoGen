/**
 * Page state of the Search workbench, at module scope so it survives
 * client-side navigation (see `generate.svelte.ts` for the pattern): query,
 * filters, results and pagination are intact when you come back.
 *
 * The inputs are snapshotted to sessionStorage (cleared when the tab closes);
 * results are not — a reload re-runs the search from the URL, like before.
 * The dataset filter has its own localStorage key (S1), written by the page's
 * effect via `persistDatasets`.
 *
 * Browser-only: the /search route sets `ssr = false`.
 */
import { browser } from "$app/environment";
import { goto } from "$app/navigation";
import { page } from "$app/state";
import { api, unwrap, getItem } from "$lib/api/client";
import { setEvaluateHandoff } from "$lib/stores/handoff";
import { uniqueId } from "$lib/id";
import type {
  CapabilitiesResponse,
  ItemDetail,
  QueryType,
  SearchHit,
  SearchMode,
  SearchPage,
  SearchTarget,
} from "$lib/api/schema";

const PAGE_SIZE = 10;
/**
 * Snippet cap for search-feedback snapshots (S3): the snapshot carries the whole
 * results page, so each snippet is bounded to keep the feedback row small — the
 * lesson of the oversized generation snapshot (commit 5b139c5).
 */
const SNIPPET_CAP = 500;
/** Saved dataset filter (S1); unknown names invalidate the whole selection. */
const CONFIG_KEY = "compogen.search.config.v1";
const SNAPSHOT_KEY = "compogen.search.session.v1";

class SearchState {
  /** From GET /v1/capabilities (null while the backend is unavailable). */
  caps: CapabilitiesResponse | null = $state(null);

  target = $state<SearchTarget>("specifications");
  queryType = $state<QueryType>("text");
  /** Per-search, URL-driven: not persisted, falls back to the rule's default. */
  mode = $state<SearchMode | null>(null);
  query = $state("");
  /** `null` = all datasets. */
  datasets = $state<string[] | null>(null);

  result = $state<SearchPage | null>(null);
  loading = $state(false);
  panelOpen = $state(false);
  /** Context of the executed search; per-hit feedback snapshots are built from it. */
  searchContext = $state<Record<string, unknown> | null>(null);
  error = $state("");
  /** True once a search ran, so returning to the tab does not re-run it. */
  hasSearched = $state(false);

  // Item viewer dialog
  viewerOpen = $state(false);
  viewerItem = $state<ItemDetail | null>(null);
  viewerLoading = $state(false);
  viewerError = $state("");
  viewerSelected = $state<string | undefined>(undefined);

  private initialized = false;

  constructor() {
    if (!browser) return;
    try {
      const raw = sessionStorage.getItem(SNAPSHOT_KEY);
      if (!raw) return;
      const s = JSON.parse(raw) as Record<string, unknown>;
      if (s.target === "specifications" || s.target === "diagrams")
        this.target = s.target;
      if (s.queryType === "text" || s.queryType === "diagram")
        this.queryType = s.queryType;
      if (typeof s.query === "string") this.query = s.query;
      if (typeof s.panelOpen === "boolean") this.panelOpen = s.panelOpen;
    } catch {
      /* corrupt snapshot */
    }
  }

  /**
   * One-shot seeding on the page's first mount. URL params win; an absent
   * `datasets` param falls back to the saved filter (S1), `datasets=` (empty)
   * is an explicit "none". Rehydrated inputs survive when the URL has none.
   */
  init(url: URL, caps: CapabilitiesResponse | null, datasetNames: string[]) {
    if (this.initialized) return;
    this.initialized = true;
    this.caps = caps;
    const params = url.searchParams;
    const target = params.get("target");
    if (target === "specifications" || target === "diagrams")
      this.target = target;
    const by = params.get("by");
    if (by === "text" || by === "diagram") this.queryType = by;
    const mode = params.get("mode");
    if (mode) this.mode = mode as SearchMode;
    const q = params.get("q");
    if (q !== null) this.query = q;
    const ds = params.get("datasets");
    this.datasets =
      ds === null
        ? this.loadSavedDatasets(datasetNames)
        : ds === ""
          ? []
          : ds.split(",");
  }

  // -- Derived reads (called from the page's $derived) --

  rule() {
    return this.caps?.search_modes.find(
      (r) => r.target === this.target && r.query_type === this.queryType,
    );
  }

  modes(): SearchMode[] {
    return this.rule()?.modes ?? [];
  }

  effectiveMode(): SearchMode | null {
    const modes = this.modes();
    return this.mode && modes.includes(this.mode)
      ? this.mode
      : (this.rule()?.default ?? null);
  }

  /** Search is meaningless (and disabled) with an explicit empty selection. */
  noDatasetsSelected() {
    return this.datasets !== null && this.datasets.length === 0;
  }

  /** `null` = all datasets is the default (C3). */
  isDefaultDatasets() {
    return this.datasets === null;
  }

  // -- Actions --

  restoreDefaults() {
    this.datasets = null;
  }

  /** Persists the dataset filter to localStorage; called by the page's effect. */
  persistDatasets() {
    try {
      localStorage.setItem(
        CONFIG_KEY,
        JSON.stringify({ datasets: this.datasets }),
      );
    } catch {
      /* storage unavailable */
    }
  }

  /** Snapshots the inputs to sessionStorage; called by the page's effect. */
  snapshot() {
    try {
      sessionStorage.setItem(
        SNAPSHOT_KEY,
        JSON.stringify({
          target: this.target,
          queryType: this.queryType,
          query: this.query,
          panelOpen: this.panelOpen,
        }),
      );
    } catch {
      /* storage unavailable */
    }
  }

  private loadSavedDatasets(names: string[]): string[] | null {
    try {
      const raw = localStorage.getItem(CONFIG_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as { datasets?: unknown };
      if (!Array.isArray(parsed.datasets)) return null;
      const valid = new Set(names);
      return parsed.datasets.every((n) => typeof n === "string" && valid.has(n))
        ? (parsed.datasets as string[])
        : null;
    } catch {
      return null;
    }
  }

  async search(pageNumber = 1) {
    if (!this.query.trim() || this.noDatasetsSelected()) return;
    this.loading = true;
    this.error = "";
    this.hasSearched = true;
    try {
      this.result = unwrap(
        await api.POST("/v1/search", {
          body: {
            query: this.query,
            target: this.target,
            query_type: this.queryType,
            mode: this.effectiveMode(),
            datasets: this.datasets,
            exclude_item_ids: [],
            page: pageNumber,
            page_size: PAGE_SIZE,
            with_snippets: true,
          },
        }),
      );
      this.searchContext = {
        // uniqueId, not crypto.randomUUID: the latter is unavailable on
        // plain-HTTP origins that are not localhost.
        id: uniqueId(),
        query: this.query.slice(0, 2000),
        query_truncated: this.query.length > 2000,
        target: this.target,
        query_type: this.queryType,
        mode: this.result.mode,
        datasets: this.datasets,
        page: this.result.page,
      };
      // eslint-disable-next-line svelte/prefer-svelte-reactivity -- local, not reactive state
      const url = new URL(page.url);
      const mode = this.effectiveMode();
      url.search = new URLSearchParams({
        q: this.query.length < 1500 ? this.query : "",
        target: this.target,
        by: this.queryType,
        ...(mode ? { mode } : {}),
        ...(this.datasets ? { datasets: this.datasets.join(",") } : {}),
      }).toString();
      void goto(url, { replaceState: true, keepFocus: true, noScroll: true });
    } catch (e) {
      this.error = (e as Error).message;
      this.result = null;
    } finally {
      this.loading = false;
    }
  }

  /**
   * Feedback snapshot for one hit (S3): the search settings and the user input
   * (via `searchContext`, query capped at 2000) plus the whole results page the
   * user was looking at — every hit reduced to the fields the result cards need
   * (title, dataset, kind, score, snippet capped at {@link SNIPPET_CAP}), with
   * ranks absolute across pages. This is what lets an admin (or the user) reopen
   * /search later and see exactly what was rated.
   */
  hitSnapshot(hit: SearchHit, index: number) {
    const page = this.result?.page ?? 1;
    const pageSize = this.result?.page_size ?? PAGE_SIZE;
    const offset = (page - 1) * pageSize;
    return {
      ...this.searchContext,
      hit_id: hit.id,
      rank: offset + index + 1,
      score: hit.score,
      total: this.result?.total ?? 0,
      page_size: pageSize,
      results: (this.result?.hits ?? []).map((h, i) => ({
        id: h.id,
        item_id: h.item_id,
        dataset: h.dataset,
        kind: h.kind,
        title: h.title,
        score: h.score,
        rank: offset + i + 1,
        snippet: (h.snippet ?? "").slice(0, SNIPPET_CAP),
        ...(h.alternatives ? { alternatives: h.alternatives } : {}),
      })),
    };
  }

  async openHit(hit: SearchHit) {
    this.viewerOpen = true;
    this.viewerLoading = true;
    this.viewerError = "";
    this.viewerItem = null;
    this.viewerSelected =
      hit.kind === "diagram"
        ? (hit.diagram_id ?? hit.id.split("/")[1])
        : undefined;
    try {
      this.viewerItem = await getItem(hit.item_id);
    } catch (e) {
      this.viewerError = (e as Error).message;
    } finally {
      this.viewerLoading = false;
    }
  }

  evaluateItem() {
    if (!this.viewerItem) return;
    const diagram =
      this.viewerItem.diagrams.find(
        (d) => d.diagram_id === this.viewerSelected,
      ) ?? this.viewerItem.diagrams[0];
    setEvaluateHandoff({
      specification: this.viewerItem.specification,
      candidate: diagram?.content ?? "",
      sourceItemId: this.viewerItem.item_id,
      generationId: null,
    });
    void goto("/evaluate?from=search");
  }
}

export const searchState = new SearchState();
