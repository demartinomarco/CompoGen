/**
 * Evaluate workbench store: reload persistence, the Generate/Search handoff
 * (reference diagram carried from generation time, G8), reference-by-id vs
 * pasted text in the request, demo picks and restore-defaults.
 */
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import type { EvaluationReport, ItemDetail } from "$lib/api/schema";
import { installStorages, type MemoryStorage } from "$lib/test/storage";

const mocks = vi.hoisted(() => ({
  getItem: vi.fn(),
  toast: { info: vi.fn(), success: vi.fn(), error: vi.fn() },
  streamEvaluation: vi.fn(),
}));

vi.mock("$app/environment", () => ({ browser: true, dev: false }));
vi.mock("svelte-sonner", () => ({ toast: mocks.toast }));
vi.mock("$lib/evaluation/stream", () => ({
  streamEvaluation: mocks.streamEvaluation,
}));
vi.mock("$lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/api/client")>()),
  getItem: mocks.getItem,
}));

const SNAPSHOT_KEY = "compogen.evaluate.session.v1";
let storage: { session: MemoryStorage; local: MemoryStorage };

async function loadStore() {
  vi.resetModules();
  return (await import("./evaluate.svelte")).getEvaluateState();
}

const twoDiagrams = {
  item_id: "se2_exams_20200904",
  title: "Exam 2020-09-04",
  dataset: "se2_exams",
  specification: "The spec.",
  diagrams: [
    { diagram_id: "v0_base", content: "@startuml\n[V0]\n@enduml" },
    { diagram_id: "v1_base", content: "@startuml\n[V1]\n@enduml" },
  ],
} as unknown as ItemDetail;

const oneDiagram = {
  ...twoDiagrams,
  item_id: "lissa_bbb",
  title: "BBB",
  diagrams: [twoDiagrams.diagrams[0]],
} as unknown as ItemDetail;

/** The variants-enabled answer for `oneDiagram`: what getItem with
 * includeVariants returns for a single-base LiSSA item (the item endpoint's
 * default answer is base-only). */
const oneDiagramWithVariants = {
  ...oneDiagram,
  diagrams: [
    twoDiagrams.diagrams[0],
    { diagram_id: "v0_shuffle_rename", content: "@startuml\n[V0-SR]\n@enduml" },
    { diagram_id: "v0_rename", content: "@startuml\n[V0-R]\n@enduml" },
  ],
} as unknown as ItemDetail;

const report = { results: [], request: {} } as unknown as EvaluationReport;

// The first import compiles EvaluationConfigForm.svelte and its UI imports.
beforeAll(async () => {
  await import("./evaluate.svelte");
}, 60_000);

beforeEach(() => {
  storage = installStorages();
  mocks.getItem.mockReset();
  mocks.toast.info.mockReset();
  mocks.streamEvaluation.mockReset();
});

afterEach(() => vi.unstubAllGlobals());

describe("evaluate store: reload persistence", () => {
  it("round-trips inputs, views, report and config through a reload", async () => {
    const s = await loadStore();
    s.specification = "spec";
    s.candidate = "@startuml\n[A]\n@enduml";
    s.generationId = "g-1";
    s.generationName = "Library";
    s.setReferenceFromItem(twoDiagrams, "v1_base");
    s.sourceVariants = oneDiagramWithVariants.diagrams.slice(1);
    s.candidateView = "graph";
    s.referenceView = "image";
    s.panelOpen = true;
    s.config.heuristics = "all";
    s.report = report;
    s.evaluatedKey = "key";
    s.savedEvaluationId = "e-1";
    s.snapshot();

    const r = await loadStore();
    r.restore();
    expect(r.specification).toBe("spec");
    expect(r.candidate).toBe("@startuml\n[A]\n@enduml");
    expect(r.generationId).toBe("g-1");
    expect(r.generationName).toBe("Library");
    // F3: restore brings the reference back, but the card stays collapsed.
    expect(r.showReference).toBe(false);
    expect(r.reference).toBe("@startuml\n[V1]\n@enduml");
    expect(r.referenceOrigin?.diagramId).toBe("v1_base");
    expect(r.sourceVariants).toEqual(oneDiagramWithVariants.diagrams.slice(1));
    expect(r.candidateView).toBe("graph");
    expect(r.referenceView).toBe("image");
    expect(r.panelOpen).toBe(true);
    expect(r.config.heuristics).toBe("all");
    expect(r.report).toEqual(report);
    expect(r.evaluatedKey).toBe("key");
    expect(r.savedEvaluationId).toBe("e-1");
    expect(r.running).toBe(false);
    expect(r.saving).toBe(false);
  });

  it("completes a partial saved config with the defaults and survives corrupt JSON", async () => {
    storage.session.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ config: { heuristics: "all" }, candidateView: "nope" }),
    );
    const s = await loadStore();
    s.restore();
    expect(s.config.heuristics).toBe("all");
    expect(s.config.metrics).toBeNull();
    expect(s.candidateView).toBe("code");

    storage.session.setItem(SNAPSHOT_KEY, "][");
    const r = await loadStore();
    r.restore();
    expect(r.candidate).toBe("");
  });
});

describe("evaluate store: request", () => {
  it("sends an unchanged dataset reference by id, an edited one as text", async () => {
    const s = await loadStore();
    s.candidate = "  @startuml\n[A]\n@enduml  ";
    s.specification = "   ";
    s.setReferenceFromItem(twoDiagrams, "v0_base");

    let req = s.request();
    expect(req.candidate).toBe("@startuml\n[A]\n@enduml");
    expect(req.specification).toBeNull();
    expect(req.reference).toEqual({
      item_id: "se2_exams_20200904",
      diagram_id: "v0_base",
    });

    // Whitespace-only edits keep the id form.
    s.reference = `\n${s.reference}\n`;
    expect(s.request().reference).toHaveProperty("item_id");

    s.reference = "@startuml\n[Edited]\n@enduml";
    req = s.request();
    expect(req.reference).toEqual({ text: "@startuml\n[Edited]\n@enduml" });
  });

  it("omits an empty reference; a collapsed card still carries its reference", async () => {
    const s = await loadStore();
    s.reference = "@startuml\n@enduml";
    s.showReference = false;
    // F3: showReference is view state (the chevron) — a collapsed card keeps
    // its reference in the request.
    expect(s.hasReference()).toBe(true);
    expect(s.request().reference).not.toBeNull();
    s.reference = "  ";
    expect(s.hasReference()).toBe(false);
    expect(s.request().reference).toBeNull();
  });

  it("removeReference clears text and origin without collapsing the card", async () => {
    const s = await loadStore();
    s.setReferenceFromItem(twoDiagrams, "v0_base");
    s.showReference = true;
    s.removeReference();
    // F3: the X clears the reference but leaves the chevron alone.
    expect(s.showReference).toBe(true);
    expect(s.reference).toBe("");
    expect(s.referenceOrigin).toBeNull();
    expect(s.request().reference).toBeNull();
  });

  it("setReferenceFromItem ignores an unknown diagram id", async () => {
    const s = await loadStore();
    s.setReferenceFromItem(twoDiagrams, "nope");
    expect(s.showReference).toBe(false);
    expect(s.referenceOrigin).toBeNull();
  });
});

describe("evaluate store: handoff (G8)", () => {
  it("uses the reference diagram chosen at generation time", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    s.report = report;
    s.evaluatedKey = "old";
    s.error = "old error";
    s.savedEvaluationId = "e-old";
    await s.applyHandoff({
      specification: "spec",
      candidate: "@startuml\n[C]\n@enduml",
      sourceItemId: "se2_exams_20200904",
      referenceDiagramId: "v1_base",
      generationId: "g-1",
      generationName: "Gen",
    });
    expect(mocks.getItem).toHaveBeenCalledWith("se2_exams_20200904");
    expect(mocks.getItem).toHaveBeenCalledWith("se2_exams_20200904", {
      includeVariants: true,
    });
    expect(s.sourceItem).toBe(twoDiagrams);
    expect(s.referenceOrigin?.diagramId).toBe("v1_base");
    // F3: the handoff restores the reference without flipping the chevron.
    expect(s.showReference).toBe(false);
    expect(s.candidate).toBe("@startuml\n[C]\n@enduml");
    expect(s.generationId).toBe("g-1");
    expect(s.generationName).toBe("Gen");
    // A new diagram invalidates the old results.
    expect(s.report).toBeNull();
    expect(s.evaluatedKey).toBe("");
    expect(s.error).toBe("");
    expect(s.savedEvaluationId).toBeNull();
  });

  it("falls back to the first diagram for older handoffs", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.applyHandoff({
      specification: "spec",
      candidate: "c",
      sourceItemId: "se2_exams_20200904",
      generationId: null,
    });
    expect(s.referenceOrigin?.diagramId).toBe("v0_base");
    expect(s.generationName).toBeNull();
  });

  it("a failed item lookup leaves no source item", async () => {
    mocks.getItem.mockRejectedValue(new Error("404"));
    const s = await loadStore();
    s.sourceItem = oneDiagram;
    await s.applyHandoff({
      specification: "spec",
      candidate: "c",
      sourceItemId: "gone",
      generationId: null,
    });
    expect(s.sourceItem).toBeNull();
  });

  it("a handoff without a source item does not fetch", async () => {
    const s = await loadStore();
    await s.applyHandoff({
      specification: "spec",
      candidate: "c",
      sourceItemId: null,
      generationId: null,
    });
    expect(mocks.getItem).not.toHaveBeenCalled();
    expect(s.request().source_item_id).toBeNull();
  });
});

describe("evaluate store: demo pick and defaults", () => {
  it("two architectures: v0 as candidate, v1 as reference", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    s.generationId = "g-1";
    s.report = report;
    await s.pickDemo(twoDiagrams);
    expect(s.candidate).toBe("@startuml\n[V0]\n@enduml");
    expect(s.referenceOrigin?.diagramId).toBe("v1_base");
    expect(s.generationId).toBeNull();
    expect(s.report).toBeNull();
    expect(s.request().source_item_id).toBe("se2_exams_20200904");
  });

  it("one architecture and no variants: no reference", async () => {
    mocks.getItem.mockResolvedValue(oneDiagram);
    const s = await loadStore();
    s.setReferenceFromItem(twoDiagrams, "v1_base");
    await s.pickDemo(oneDiagram);
    expect(s.showReference).toBe(false);
    expect(s.reference).toBe("");
    expect(s.referenceOrigin).toBeNull();
  });

  it("single base: the shuffle_rename variant is loaded and becomes the reference", async () => {
    mocks.getItem.mockResolvedValue(oneDiagramWithVariants);
    const s = await loadStore();
    s.setReferenceFromItem(twoDiagrams, "v1_base");
    await s.pickDemo(oneDiagram);
    expect(s.candidate).toBe("@startuml\n[V0]\n@enduml");
    // F3: picking keeps the card collapsed; the reference is set underneath.
    expect(s.showReference).toBe(false);
    expect(s.reference).toBe("@startuml\n[V0-SR]\n@enduml");
    expect(s.referenceOrigin?.diagramId).toBe("v0_shuffle_rename");
    expect(s.request().reference).toEqual({
      item_id: "lissa_bbb",
      diagram_id: "v0_shuffle_rename",
    });
    // The variants ride the store so the picker can offer them (review).
    expect(s.sourceVariants.map((d) => d.diagram_id)).toEqual([
      "v0_shuffle_rename",
      "v0_rename",
    ]);
    expect(mocks.getItem).toHaveBeenCalledWith("lissa_bbb", {
      includeVariants: true,
    });
  });

  it("restoreDefaults resets the config", async () => {
    const s = await loadStore();
    expect(s.isDefaultConfig()).toBe(true);
    s.config.heuristics = "all";
    s.config.judge_model = "judge";
    expect(s.isDefaultConfig()).toBe(false);
    s.restoreDefaults();
    expect(s.isDefaultConfig()).toBe(true);
  });

  it("does not evaluate without a candidate", async () => {
    const s = await loadStore();
    s.candidate = "   ";
    await s.runEvaluation();
    expect(s.running).toBe(false);
    expect(s.report).toBeNull();
  });
});

describe("evaluate store: snapshot view (D2)", () => {
  const candidate = "@startuml\n[A] -- B\n@enduml";

  function savedEval(overrides: Record<string, unknown> = {}) {
    return {
      evaluation: {
        id: "e-1",
        created_at: "2026-12-01T10:00:00Z",
        generation_id: null,
        report: {
          id: "e-1",
          request: {
            candidate,
            specification: "the spec",
            source_item_id: "se2_exams_20200904",
            reference: { item_id: "se2_exams_20200904", diagram_id: "v1_base" },
            metrics: null,
            judge_model: null,
            embedding_model: null,
            heuristics: "default",
          },
          results: [{ metric: "syntax" }],
        },
      },
      savedId: "e-1",
      label: "Saved evaluation by alice",
      ...overrides,
    } as never;
  }

  it("reopens a saved evaluation without running anything", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    expect(s.candidate).toBe(candidate);
    expect(s.specification).toBe("the spec");
    expect(s.report?.results).toHaveLength(1);
    expect(s.savedEvaluationId).toBe("e-1");
    expect(s.snapshotView?.label).toBe("Saved evaluation by alice");
    // The id reference resolved to the item's diagram text.
    expect(s.reference).toBe("@startuml\n[V1]\n@enduml");
    expect(s.referenceOrigin).toMatchObject({
      itemId: "se2_exams_20200904",
      diagramId: "v1_base",
    });
    expect(mocks.streamEvaluation).not.toHaveBeenCalled();
  });

  it("is not stale right after loading (the report matches the restored request)", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    expect(JSON.stringify(s.request())).toBe(s.evaluatedKey);
  });

  it("loads a text reference without fetching an item", async () => {
    const s = await loadStore();
    await s.loadSnapshot(
      savedEval({
        evaluation: {
          id: "e-2",
          created_at: "2026-12-02T10:00:00Z",
          report: {
            id: "e-2",
            request: {
              candidate,
              reference: { text: "@startuml\n[T]\n@enduml" },
            },
            results: [],
          },
        },
      }),
    );
    expect(s.reference).toBe("@startuml\n[T]\n@enduml");
    // F3: restored text, collapsed card.
    expect(s.showReference).toBe(false);
    expect(mocks.getItem).not.toHaveBeenCalled();
  });

  it("an admin reopening someone else's item gets no savedId", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval({ savedId: null }));
    expect(s.savedEvaluationId).toBeNull();
    expect(s.report).not.toBeNull();
  });

  it("keeps the banner across a reload", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    s.snapshot();
    const s2 = await loadStore();
    s2.restore();
    expect(s2.snapshotView?.label).toBe("Saved evaluation by alice");
    expect(s2.candidate).toBe(candidate);
    expect(s2.report?.id).toBe("e-1");
    s2.syncSnapshotView();
    expect(s2.snapshotView?.label).toBe("Saved evaluation by alice");
  });

  it("drops the banner with a toast when an input deviates", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    s.candidate = "edited";
    s.syncSnapshotView();
    expect(s.snapshotView).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "You are no longer viewing the snapshot.",
    );
  });

  it("drops the banner when the config deviates", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    s.config.judge_model = "other-judge";
    s.syncSnapshotView();
    expect(s.snapshotView).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalled();
  });

  it("exit clears the banner without a toast and keeps the report", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    s.exitSnapshot();
    expect(s.snapshotView).toBeNull();
    expect(s.report).not.toBeNull();
    expect(mocks.toast.info).not.toHaveBeenCalled();
  });

  it("a new run clears the banner with a toast", async () => {
    mocks.getItem.mockResolvedValue(twoDiagrams);
    mocks.streamEvaluation.mockResolvedValue({ error: null, report: null });
    const s = await loadStore();
    await s.loadSnapshot(savedEval());
    await s.runEvaluation();
    expect(s.snapshotView).toBeNull();
    expect(mocks.streamEvaluation).toHaveBeenCalled();
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "You are no longer viewing the snapshot.",
    );
  });
});

describe("evaluate store: clear all (C26)", () => {
  it("clears inputs, the report and the settings back to defaults", async () => {
    const s = await loadStore();
    s.specification = "The spec.";
    s.candidate = "@startuml\n[V0]\n@enduml";
    s.sourceItem = twoDiagrams;
    s.generationId = "g-1";
    s.generationName = "BBB";
    s.setReferenceFromItem(twoDiagrams, "v1_base");
    s.report = report;
    s.evaluatedKey = "key";
    s.error = "boom";
    s.pendingMetrics = ["m"];
    s.savedEvaluationId = "e-1";
    s.snapshotView = {
      label: "x",
      loadedSpec: "y",
      loadedCandidate: "z",
      loadedReference: "r",
      loadedConfig: { ...s.config },
    };
    s.config = { ...s.config, heuristics: "all" };
    s.candidateView = "image";

    s.clearAll();

    expect(s.specification).toBe("");
    expect(s.candidate).toBe("");
    expect(s.sourceItem).toBeNull();
    expect(s.generationId).toBeNull();
    expect(s.generationName).toBeNull();
    expect(s.showReference).toBe(false);
    expect(s.reference).toBe("");
    expect(s.referenceOrigin).toBeNull();
    expect(s.report).toBeNull();
    expect(s.evaluatedKey).toBe("");
    expect(s.error).toBe("");
    expect(s.pendingMetrics).toEqual([]);
    expect(s.savedEvaluationId).toBeNull();
    expect(s.snapshotView).toBeNull();
    expect(s.isDefaultConfig()).toBe(true);
    // Preferences are not session content: the viewer tabs survive the clear.
    expect(s.candidateView).toBe("image");
  });

  it("a cleared page restores clean after a reload", async () => {
    const s = await loadStore();
    s.specification = "The spec.";
    s.candidate = "@startuml\n[V0]\n@enduml";
    s.report = report;
    s.evaluatedKey = "key";
    s.savedEvaluationId = "e-1";
    s.candidateView = "image";
    s.clearAll();
    s.snapshot();

    const r = await loadStore();
    r.restore();
    expect(r.specification).toBe("");
    expect(r.candidate).toBe("");
    expect(r.report).toBeNull();
    expect(r.savedEvaluationId).toBeNull();
    expect(r.isDefaultConfig()).toBe(true);
    expect(r.candidateView).toBe("image");
  });
});
