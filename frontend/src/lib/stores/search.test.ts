/**
 * Search workbench store: URL-driven seeding, the saved dataset filter (S1),
 * select-all/none semantics, mode resolution and the Search → Evaluate handoff.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import capabilitiesFixture from "$lib/server/mock/fixtures/capabilities.json";
import type {
  CapabilitiesResponse,
  ItemDetail,
  SearchHit,
} from "$lib/api/schema";
import { installStorages, type MemoryStorage } from "$lib/test/storage";

const mocks = vi.hoisted(() => ({
  goto: vi.fn(),
  getItem: vi.fn(),
  post: vi.fn(),
  toast: { info: vi.fn(), success: vi.fn(), error: vi.fn() },
}));

vi.mock("$app/environment", () => ({ browser: true, dev: false }));
vi.mock("$app/navigation", () => ({ goto: mocks.goto }));
vi.mock("svelte-sonner", () => ({ toast: mocks.toast }));
vi.mock("$app/state", () => ({
  page: { url: new URL("http://localhost/search") },
}));
vi.mock("$lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/api/client")>()),
  api: { POST: mocks.post },
  getItem: mocks.getItem,
}));

const caps = capabilitiesFixture as unknown as CapabilitiesResponse;
const NAMES = ["lissa", "se2_exams"];
const CONFIG_KEY = "compogen.search.config.v1";
const SNAPSHOT_KEY = "compogen.search.session.v1";
let storage: { session: MemoryStorage; local: MemoryStorage };

async function loadStore() {
  vi.resetModules();
  return (await import("./search.svelte")).getSearchState();
}

const url = (query: string) => new URL(`http://localhost/search${query}`);

beforeEach(() => {
  storage = installStorages();
  mocks.goto.mockReset();
  mocks.getItem.mockReset();
  mocks.post.mockReset();
  mocks.toast.info.mockReset();
});
afterEach(() => vi.unstubAllGlobals());

describe("search store: seeding", () => {
  it("URL params win over the rehydrated inputs", async () => {
    storage.session.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ target: "specifications", query: "old" }),
    );
    const s = await loadStore();
    s.init(url("?q=new&target=diagrams&by=diagram"), caps);
    s.restore(NAMES);
    expect(s.query).toBe("new");
    expect(s.target).toBe("diagrams");
    expect(s.queryType).toBe("diagram");
  });

  it("keeps the rehydrated query when the URL has none, and seeds only once", async () => {
    storage.session.setItem(SNAPSHOT_KEY, JSON.stringify({ query: "kept" }));
    const s = await loadStore();
    s.init(url(""), caps);
    s.restore(NAMES);
    expect(s.query).toBe("kept");
    s.init(url("?q=later"), caps);
    s.restore(NAMES);
    expect(s.query).toBe("kept");
  });

  it("ignores invalid targets and query types", async () => {
    const s = await loadStore();
    s.init(url("?target=bogus&by=bogus"), caps);
    expect(s.target).toBe("specifications");
    expect(s.queryType).toBe("text");
  });

  it("datasets: absent → saved filter, empty → none, list → explicit", async () => {
    storage.local.setItem(CONFIG_KEY, JSON.stringify({ datasets: ["lissa"] }));
    let s = await loadStore();
    s.init(url(""), caps);
    s.restore(NAMES);
    expect(s.datasets).toEqual(["lissa"]);

    s = await loadStore();
    s.init(url("?datasets="), caps);
    s.restore(NAMES);
    expect(s.datasets).toEqual([]);
    expect(s.noDatasetsSelected()).toBe(true);

    s = await loadStore();
    s.init(url("?datasets=se2_exams"), caps);
    s.restore(NAMES);
    expect(s.datasets).toEqual(["se2_exams"]);
  });

  it("a saved filter with an unknown dataset falls back to all", async () => {
    storage.local.setItem(
      CONFIG_KEY,
      JSON.stringify({ datasets: ["lissa", "gone"] }),
    );
    const s = await loadStore();
    s.init(url(""), caps);
    s.restore(NAMES);
    expect(s.datasets).toBeNull();
    expect(s.isDefaultDatasets()).toBe(true);
  });

  it("persists the dataset filter and restores defaults to all", async () => {
    const s = await loadStore();
    s.datasets = ["lissa"];
    s.persistDatasets();
    expect(JSON.parse(storage.local.getItem(CONFIG_KEY)!)).toEqual({
      datasets: ["lissa"],
    });
    expect(s.isDefaultDatasets()).toBe(false);
    s.restoreDefaults();
    expect(s.datasets).toBeNull();
    expect(s.isDefaultDatasets()).toBe(true);
    expect(s.noDatasetsSelected()).toBe(false);
  });
});

describe("search store: modes", () => {
  it("falls back to the rule's default for unsupported modes", async () => {
    const s = await loadStore();
    s.init(url("?mode=not-a-mode"), caps);
    const rule = s.rule();
    expect(rule).toBeDefined();
    expect(s.effectiveMode()).toBe(rule!.default);
    const other = s.modes().find((m) => m !== rule!.default);
    if (other) {
      s.mode = other;
      expect(s.effectiveMode()).toBe(other);
    }
  });

  it("without capabilities there are no modes", async () => {
    const s = await loadStore();
    s.init(url(""), null);
    expect(s.modes()).toEqual([]);
    expect(s.effectiveMode()).toBeNull();
  });
});

describe("search store: running a search", () => {
  it("does nothing for an empty query or an explicit empty selection", async () => {
    const s = await loadStore();
    s.init(url("?datasets="), caps);
    s.query = "library";
    await s.search();
    s.datasets = null;
    s.query = "  ";
    await s.search();
    expect(mocks.post).not.toHaveBeenCalled();
    expect(s.hasSearched).toBe(false);
  });

  it("sends the filters and mirrors them into the URL", async () => {
    const s = await loadStore();
    s.init(url("?datasets=lissa"), caps);
    s.query = "library";
    mocks.post.mockResolvedValue({
      data: { hits: [], page: 2, page_size: 10, total: 0, mode: "bm25" },
      response: new Response(null, { status: 200 }),
    });
    await s.search(2);
    const body = mocks.post.mock.calls[0][1].body;
    expect(body).toMatchObject({
      query: "library",
      datasets: ["lissa"],
      page: 2,
      target: "specifications",
    });
    expect(s.hasSearched).toBe(true);
    expect(s.searchContext?.id).toEqual(expect.any(String));
    const target = mocks.goto.mock.calls[0][0] as URL;
    expect(target.searchParams.get("q")).toBe("library");
    expect(target.searchParams.get("datasets")).toBe("lissa");
  });

  it("surfaces a failed search as an error", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.query = "library";
    mocks.post.mockResolvedValue({
      error: { detail: "Empty query." },
      response: new Response(null, { status: 422 }),
    });
    await s.search();
    expect(s.error).toBe("Empty query.");
    expect(s.result).toBeNull();
    expect(s.loading).toBe(false);
  });
});

describe("search store: hits", () => {
  const item = {
    item_id: "x",
    specification: "spec",
    diagrams: [
      { diagram_id: "v0_base", content: "@startuml\n[0]\n@enduml" },
      { diagram_id: "v1_base", content: "@startuml\n[1]\n@enduml" },
    ],
  } as unknown as ItemDetail;

  it("ranks feedback snapshots across pages", async () => {
    const s = await loadStore();
    s.result = { page: 3, page_size: 10, hits: [] } as never;
    s.searchContext = { id: "ctx" };
    const snap = s.hitSnapshot({ id: "h", score: 1.5 } as SearchHit, 2);
    expect(snap).toMatchObject({
      id: "ctx",
      hit_id: "h",
      rank: 23,
      score: 1.5,
    });
  });

  it("stores the whole results page with capped snippets (S3)", async () => {
    const s = await loadStore();
    s.result = {
      page: 2,
      page_size: 10,
      total: 25,
      hits: [
        {
          id: "a",
          item_id: "a",
          dataset: "lissa",
          kind: "specification",
          title: "First",
          score: 2,
          snippet: "x".repeat(600),
        },
        {
          id: "b/v1_base",
          item_id: "b",
          dataset: "se2_exams",
          kind: "diagram",
          title: "Second",
          score: 1,
          snippet: null,
          alternatives: ["v1_base", "v2_base"],
        },
      ],
    } as never;
    s.searchContext = { id: "ctx", query: "q" };
    const snap = s.hitSnapshot({ id: "b/v1_base", score: 1 } as SearchHit, 1);
    // Result-page metadata + absolute ranks across pages.
    expect(snap).toMatchObject({
      id: "ctx",
      query: "q",
      total: 25,
      page_size: 10,
      hit_id: "b/v1_base",
      rank: 12,
      score: 1,
    });
    expect(snap.results).toHaveLength(2);
    expect(snap.results[0]).toMatchObject({
      id: "a",
      item_id: "a",
      dataset: "lissa",
      kind: "specification",
      title: "First",
      rank: 11,
    });
    expect(snap.results[0].snippet).toHaveLength(500);
    expect(snap.results[1]).toMatchObject({
      id: "b/v1_base",
      rank: 12,
      snippet: "",
      alternatives: ["v1_base", "v2_base"],
    });
  });

  it("opens a diagram hit on its diagram and hands it to Evaluate", async () => {
    mocks.getItem.mockResolvedValue(item);
    const s = await loadStore();
    await s.openHit({
      id: "x/v1_base",
      item_id: "x",
      kind: "diagram",
    } as unknown as SearchHit);
    expect(s.viewerSelected).toBe("v1_base");
    expect(s.viewerItem).toBe(item);

    s.evaluateItem();
    expect(mocks.goto).toHaveBeenCalledWith("/evaluate?from=search");
    const { takeEvaluateHandoff } = await import("./handoff");
    expect(takeEvaluateHandoff()).toMatchObject({
      candidate: "@startuml\n[1]\n@enduml",
      sourceItemId: "x",
      generationId: null,
    });
  });
});

describe("search store: snapshot view (D3)", () => {
  function snap(overrides: Record<string, unknown> = {}) {
    return {
      snapshot: {
        query: "library",
        target: "specifications",
        query_type: "text",
        mode: "lexical",
        datasets: ["lissa"],
        page: 2,
        total: 25,
        page_size: 10,
        results: [
          {
            id: "a",
            item_id: "a",
            dataset: "lissa",
            kind: "specification",
            title: "A library",
            score: 1.2,
            snippet: "…library…",
          },
          {
            id: "b/v1_base",
            item_id: "b",
            dataset: "se2_exams",
            kind: "diagram",
            title: "B",
            score: 0.9,
            snippet: null,
            alternatives: ["v1_base", "v2_base"],
          },
        ],
      },
      label: "Search 'library' by alice",
      ...overrides,
    } as never;
  }

  it("reopens the rated results page without searching", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap());
    expect(s.query).toBe("library");
    expect(s.target).toBe("specifications");
    expect(s.queryType).toBe("text");
    expect(s.mode).toBe("lexical");
    expect(s.datasets).toEqual(["lissa"]);
    expect(s.result?.total).toBe(25);
    expect(s.result?.page).toBe(2);
    expect(s.result?.hits[0]).toMatchObject({
      id: "a",
      item_id: "a",
      title: "A library",
      score: 1.2,
      snippet: "…library…",
      source: "dataset",
    });
    expect(s.result?.hits[1]).toMatchObject({
      id: "b/v1_base",
      alternatives: ["v1_base", "v2_base"],
    });
    // The page's auto-run effect must stay away: results are already there.
    expect(s.hasSearched).toBe(true);
    expect(s.snapshotView?.label).toBe("Search 'library' by alice");
    expect(s.searchContext).toMatchObject({ query: "library", page: 2 });
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("falls back to the rule's default mode when the snapshot lacks one", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap({ snapshot: { query: "q", results: [] } }));
    expect(s.result?.mode).toBe(s.effectiveMode() ?? "lexical");
  });

  it("keeps the banner and the results across a reload", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap());
    s.snapshot();
    const s2 = await loadStore();
    s2.init(url(""), caps);
    s2.restore(NAMES);
    expect(s2.snapshotView?.label).toBe("Search 'library' by alice");
    expect(s2.query).toBe("library");
    expect(s2.datasets).toEqual(["lissa"]);
    expect(s2.mode).toBe("lexical");
    expect(s2.result?.hits).toHaveLength(2);
    expect(s2.hasSearched).toBe(true);
    s2.syncSnapshotView();
    expect(s2.snapshotView?.label).toBe("Search 'library' by alice");
  });

  it("a snapshot view survives a reload with URL params (the view wins)", async () => {
    storage.local.setItem(
      CONFIG_KEY,
      JSON.stringify({ datasets: ["se2_exams"] }),
    );
    const s = await loadStore();
    s.loadSnapshot(snap());
    s.snapshot();
    // Reload with URL params: the view's inputs replace them, and the saved
    // filter does not overwrite the view's dataset selection.
    const s2 = await loadStore();
    s2.init(url("?q=other&datasets=se2_exams"), caps);
    s2.restore(NAMES);
    expect(s2.query).toBe("library");
    expect(s2.datasets).toEqual(["lissa"]);
    expect(s2.snapshotView?.label).toBe("Search 'library' by alice");
  });

  it("viewing does not overwrite the saved dataset filter", async () => {
    storage.local.setItem(
      CONFIG_KEY,
      JSON.stringify({ datasets: ["se2_exams"] }),
    );
    const s = await loadStore();
    s.loadSnapshot(snap());
    s.persistDatasets();
    expect(JSON.parse(storage.local.getItem(CONFIG_KEY)!)).toEqual({
      datasets: ["se2_exams"],
    });
  });

  it("drops the banner with a toast when an input deviates", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap());
    s.query = "something else";
    s.syncSnapshotView();
    expect(s.snapshotView).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "You are no longer viewing the snapshot.",
    );
  });

  it("drops the banner when the dataset filter deviates", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap());
    s.datasets = null;
    s.syncSnapshotView();
    expect(s.snapshotView).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalled();
  });

  it("exit clears the banner without a toast and keeps the results", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap());
    s.exitSnapshot();
    expect(s.snapshotView).toBeNull();
    expect(s.result?.hits).toHaveLength(2);
    expect(mocks.toast.info).not.toHaveBeenCalled();
  });

  it("a new search clears the banner with a toast", async () => {
    const s = await loadStore();
    s.init(url(""), caps);
    s.loadSnapshot(snap());
    mocks.post.mockResolvedValue({
      data: { hits: [], page: 1, page_size: 10, total: 0, mode: "lexical" },
      response: new Response(null, { status: 200 }),
    });
    await s.search(1);
    expect(s.snapshotView).toBeNull();
    expect(mocks.post).toHaveBeenCalled();
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "You are no longer viewing the snapshot.",
    );
  });
});
