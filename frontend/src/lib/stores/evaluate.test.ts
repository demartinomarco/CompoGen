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
}));

vi.mock("$app/environment", () => ({ browser: true, dev: false }));
vi.mock("svelte-sonner", () => ({ toast: mocks.toast }));
vi.mock("$lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/api/client")>()),
  getItem: mocks.getItem,
}));

const SNAPSHOT_KEY = "compogen.evaluate.session.v1";
let storage: { session: MemoryStorage; local: MemoryStorage };

async function loadStore() {
  vi.resetModules();
  return (await import("./evaluate.svelte")).evaluateState;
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

const report = { results: [], request: {} } as unknown as EvaluationReport;

// The first import compiles EvaluationConfigForm.svelte and its UI imports.
beforeAll(async () => {
  await import("./evaluate.svelte");
}, 60_000);

beforeEach(() => {
  storage = installStorages();
  mocks.getItem.mockReset();
  mocks.toast.info.mockReset();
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
    s.candidateView = "graph";
    s.referenceView = "image";
    s.panelOpen = true;
    s.config.heuristics = "all";
    s.report = report;
    s.evaluatedKey = "key";
    s.savedEvaluationId = "e-1";
    s.snapshot();

    const r = await loadStore();
    expect(r.specification).toBe("spec");
    expect(r.candidate).toBe("@startuml\n[A]\n@enduml");
    expect(r.generationId).toBe("g-1");
    expect(r.generationName).toBe("Library");
    expect(r.showReference).toBe(true);
    expect(r.reference).toBe("@startuml\n[V1]\n@enduml");
    expect(r.referenceOrigin?.diagramId).toBe("v1_base");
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
    expect(s.config.heuristics).toBe("all");
    expect(s.config.metrics).toBeNull();
    expect(s.candidateView).toBe("code");

    storage.session.setItem(SNAPSHOT_KEY, "][");
    const r = await loadStore();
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

  it("omits the reference when hidden or empty", async () => {
    const s = await loadStore();
    s.reference = "@startuml\n@enduml";
    s.showReference = false;
    expect(s.request().reference).toBeNull();
    s.showReference = true;
    s.reference = "  ";
    expect(s.hasReference()).toBe(false);
    expect(s.request().reference).toBeNull();
  });

  it("removeReference clears text and origin", async () => {
    const s = await loadStore();
    s.setReferenceFromItem(twoDiagrams, "v0_base");
    s.removeReference();
    expect(s.showReference).toBe(false);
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
    expect(s.sourceItem).toBe(twoDiagrams);
    expect(s.referenceOrigin?.diagramId).toBe("v1_base");
    expect(s.showReference).toBe(true);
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
    const s = await loadStore();
    s.generationId = "g-1";
    s.report = report;
    s.pickDemo(twoDiagrams);
    expect(s.candidate).toBe("@startuml\n[V0]\n@enduml");
    expect(s.referenceOrigin?.diagramId).toBe("v1_base");
    expect(s.generationId).toBeNull();
    expect(s.report).toBeNull();
    expect(s.request().source_item_id).toBe("se2_exams_20200904");
  });

  it("one architecture: no reference", async () => {
    const s = await loadStore();
    s.setReferenceFromItem(twoDiagrams, "v1_base");
    s.pickDemo(oneDiagram);
    expect(s.showReference).toBe(false);
    expect(s.reference).toBe("");
    expect(s.referenceOrigin).toBeNull();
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
