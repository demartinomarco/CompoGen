/**
 * Generate workbench store: survives tab switches (module scope) and reloads
 * (sessionStorage snapshot), restore-defaults, the visible auto-run debounce,
 * per-run reset and the single Open-in-Evaluate handoff.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import capabilitiesFixture from "$lib/server/mock/fixtures/capabilities.json";
import { defaultGenerationConfig } from "$lib/config/constraints";
import type {
  CapabilitiesResponse,
  GenerationRecord,
  ItemDetail,
} from "$lib/api/schema";
import {
  createGenerationState,
  type GenerationState,
} from "$lib/generation/stream";
import { installStorages, type MemoryStorage } from "$lib/test/storage";

const mocks = vi.hoisted(() => ({
  goto: vi.fn(),
  toast: { info: vi.fn(), success: vi.fn(), error: vi.fn() },
  streamGeneration: vi.fn(),
}));

vi.mock("$app/environment", () => ({ browser: true, dev: false }));
vi.mock("$app/navigation", () => ({ goto: mocks.goto }));
vi.mock("svelte-sonner", () => ({ toast: mocks.toast }));
vi.mock("$lib/generation/stream", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/generation/stream")>()),
  streamGeneration: mocks.streamGeneration,
}));

const caps = capabilitiesFixture as unknown as CapabilitiesResponse;
const SNAPSHOT_KEY = "compogen.generate.session.v1";
const CONFIG_KEY = "compogen.generate.config.v2";
const LONG_SPEC =
  "A library system where members borrow books and librarians manage the catalog.";

let storage: { session: MemoryStorage; local: MemoryStorage };

/** A fresh module instance, i.e. what a page reload sees. */
async function loadStore() {
  vi.resetModules();
  const mod = await import("./generate.svelte");
  return mod.getGenerateState();
}

function completedGen(diagram = "@startuml\n[A]\n@enduml"): GenerationState {
  return {
    steps: [{ type: "thinking", content: "plan" } as never],
    output: diagram,
    diagram,
    record: null,
    config: null,
    adjustments: [],
    excludedItemIds: [],
    examples: [],
    tokenUsage: null,
    stopReason: null,
    outputRule: null,
    live: { thinking: "", output: "" },
    error: "",
    status: "Done",
    done: true,
  };
}

const item = {
  item_id: "lissa_bbb",
  title: "BigBlueButton",
  dataset: "lissa",
  specification: LONG_SPEC,
  diagrams: [
    { diagram_id: "v0_base", content: "@startuml\n[X]\n@enduml" },
    { diagram_id: "v1_base", content: "@startuml\n[Y]\n@enduml" },
  ],
} as unknown as ItemDetail;

beforeEach(() => {
  storage = installStorages();
  mocks.goto.mockReset();
  mocks.toast.info.mockReset();
  mocks.streamGeneration.mockReset();
  mocks.streamGeneration.mockResolvedValue(undefined);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("generate store: reload persistence (sessionStorage snapshot)", () => {
  it("starts blank without a snapshot", async () => {
    const s = await loadStore();
    s.restore();
    expect(s.specification).toBe("");
    expect(s.sourceItem).toBeNull();
    expect(s.running).toBe(false);
    expect(s.hasResult()).toBe(false);
  });

  it("round-trips the non-streaming state through a reload", async () => {
    const s = await loadStore();
    s.specification = "spec";
    s.sourceItem = { id: "lissa_bbb", title: "BBB" };
    s.specCustom = true;
    s.referenceDiagramId = "v0_base";
    s.savedId = "g-1";
    s.diagramView = "graph";
    s.panelOpen = true;
    s.gen = completedGen();
    s.snapshot();

    const r = await loadStore();
    r.restore();
    expect(r.specification).toBe("spec");
    expect(r.sourceItem).toEqual({ id: "lissa_bbb", title: "BBB" });
    expect(r.specCustom).toBe(true);
    expect(r.referenceDiagramId).toBe("v0_base");
    expect(r.savedId).toBe("g-1");
    expect(r.diagramView).toBe("graph");
    expect(r.panelOpen).toBe(true);
    expect(r.gen.diagram).toBe(completedGen().diagram);
    expect(r.hasResult()).toBe(true);
    // A reload never resurrects a running stream.
    expect(r.running).toBe(false);
  });

  it("never snapshots an unfinished run", async () => {
    const s = await loadStore();
    s.gen = { ...completedGen(), done: false, status: "Generating" };
    s.snapshot();
    expect(JSON.parse(storage.session.getItem(SNAPSHOT_KEY)!).gen).toBeNull();

    const r = await loadStore();
    r.restore();
    expect(r.gen.diagram).toBe("");
    expect(r.gen.done).toBe(false);
  });

  it("ignores invalid fields and survives a corrupt snapshot", async () => {
    storage.session.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ specification: 42, diagramView: "bogus" }),
    );
    const s = await loadStore();
    s.restore();
    expect(s.specification).toBe("");
    expect(s.diagramView).toBe("image");

    storage.session.setItem(SNAPSHOT_KEY, "{not json");
    const r = await loadStore();
    r.restore();
    expect(r.specification).toBe("");
  });

  it("fills fields missing from an older snapshot's gen with the fresh defaults", async () => {
    storage.session.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ gen: { diagram: "@startuml\n@enduml", done: true } }),
    );
    const s = await loadStore();
    s.restore();
    expect(s.gen.diagram).toBe("@startuml\n@enduml");
    expect(s.gen.steps).toEqual([]);
    expect(s.gen.examples).toEqual([]);
  });
});

describe("generate store: config seeding and restore defaults", () => {
  it("seeds the canonical defaults once, with prefilled decoding values", async () => {
    const s = await loadStore();
    s.init(caps);
    expect(s.config).not.toBeNull();
    expect(s.isDefaultConfig()).toBe(true);
    expect(s.config!.decoding.temperature).not.toBeNull();
    expect(s.config!.decoding.max_tokens).not.toBeNull();

    // A later mount keeps the live config.
    s.config!.decoding.seed = 1234;
    s.init(null);
    expect(s.config!.decoding.seed).toBe(1234);
    expect(s.caps).toBe(caps);
  });

  it("restores a saved config from localStorage", async () => {
    const s = await loadStore();
    s.init(caps);
    s.config!.decoding.seed = 77;
    s.saveConfig();

    const r = await loadStore();
    r.init(caps);
    r.restore();
    expect(r.config!.decoding.seed).toBe(77);
    expect(r.isDefaultConfig()).toBe(false);
  });

  it("falls back to the defaults when the saved model is unknown or the JSON is corrupt", async () => {
    const s = await loadStore();
    s.init(caps);
    const saved = JSON.parse(JSON.stringify(s.config));
    saved.model.model = "no-such-model";
    storage.local.setItem(CONFIG_KEY, JSON.stringify(saved));
    const r = await loadStore();
    r.init(caps);
    r.restore();
    expect(r.isDefaultConfig()).toBe(true);

    storage.local.setItem(CONFIG_KEY, "{oops");
    const q = await loadStore();
    expect(() => q.init(caps)).not.toThrow();
    q.restore();
    expect(q.isDefaultConfig()).toBe(true);
  });

  it("restoreDefaults resets the config to a fresh copy of the defaults", async () => {
    const s = await loadStore();
    s.init(caps);
    s.config!.decoding.seed = 5;
    s.config!.prompting.few_shot.k = 3;
    expect(s.isDefaultConfig()).toBe(false);

    s.restoreDefaults();
    expect(s.isDefaultConfig()).toBe(true);
    // Mutating the restored config in place (as the bound form does) must
    // not leak into the reference defaults.
    s.config!.decoding.seed = 9;
    expect(s.defaultConfig().decoding.seed).not.toBe(9);
    expect(s.isDefaultConfig()).toBe(false);
  });

  it("cannot generate without a specification", async () => {
    const s = await loadStore();
    expect(s.canGenerate()).toBe(false);
    s.init(caps);
    expect(s.canGenerate()).toBe(false);
    s.specification = "   ";
    expect(s.canGenerate()).toBe(false);
    s.specification = LONG_SPEC;
    expect(s.canGenerate()).toBe(true);
  });
});

describe("generate store: auto-run debounce (G15)", () => {
  async function ready() {
    vi.useFakeTimers();
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    return s;
  }

  it("shows a countdown and fires once after the delay", async () => {
    const s = await ready();
    s.scheduleAuto();
    expect(s.autoPending).toBe(true);
    expect(s.autoIn).toBe(3);

    await vi.advanceTimersByTimeAsync(1000);
    expect(s.autoPending).toBe(true);
    expect(s.autoIn).toBe(2);
    expect(mocks.streamGeneration).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(1600);
    expect(s.autoPending).toBe(false);
    expect(s.autoIn).toBe(0);
    expect(mocks.streamGeneration).toHaveBeenCalledTimes(1);
    const body = mocks.streamGeneration.mock.calls[0][0];
    expect(body.specification).toBe(LONG_SPEC);
  });

  it("a new keystroke supersedes the pending run", async () => {
    const s = await ready();
    s.scheduleAuto();
    await vi.advanceTimersByTimeAsync(2000);
    s.specification = LONG_SPEC + " More.";
    s.scheduleAuto();
    await vi.advanceTimersByTimeAsync(2000);
    expect(mocks.streamGeneration).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(600);
    expect(mocks.streamGeneration).toHaveBeenCalledTimes(1);
  });

  it("turning Auto off mid-countdown clears the pending chip and the run", async () => {
    const s = await ready();
    s.scheduleAuto();
    s.autoGenerate = false;
    expect(s.autoPending).toBe(false);
    expect(s.autoIn).toBe(0);
    await vi.advanceTimersByTimeAsync(5000);
    expect(mocks.streamGeneration).not.toHaveBeenCalled();

    // With Auto off, scheduling is a no-op.
    s.scheduleAuto();
    expect(s.autoPending).toBe(false);
  });

  it("does not fire below the minimum specification length", async () => {
    const s = await ready();
    s.specification = "too short";
    s.scheduleAuto();
    await vi.advanceTimersByTimeAsync(3000);
    expect(s.autoPending).toBe(false);
    expect(mocks.streamGeneration).not.toHaveBeenCalled();
  });

  it("does not re-run an unchanged request", async () => {
    const s = await ready();
    await s.generate();
    expect(mocks.streamGeneration).toHaveBeenCalledTimes(1);
    s.scheduleAuto();
    await vi.advanceTimersByTimeAsync(3000);
    expect(mocks.streamGeneration).toHaveBeenCalledTimes(1);
  });

  it("a manual generate cancels the pending countdown", async () => {
    const s = await ready();
    s.scheduleAuto();
    await s.generate();
    expect(s.autoPending).toBe(false);
    await vi.advanceTimersByTimeAsync(3000);
    expect(mocks.streamGeneration).toHaveBeenCalledTimes(1);
  });
});

describe("generate store: run isolation (G9/G10)", () => {
  it("each run starts from a blank state, bumps runId and drops the saved id", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    s.gen = completedGen("@startuml\n[Old]\n@enduml");
    s.savedId = "g-old";
    const before = s.runId;

    let seen: { gen: GenerationState; runId: number; savedId: unknown } | null =
      null;
    mocks.streamGeneration.mockImplementationOnce(async () => {
      seen = { gen: s.gen, runId: s.runId, savedId: s.savedId };
      throw new Error("boom");
    });
    await s.generate();

    expect(seen!.gen.diagram).toBe("");
    expect(seen!.gen.steps).toEqual([]);
    expect(seen!.runId).toBe(before + 1);
    expect(seen!.savedId).toBeNull();
    // The failure carries no trace of the previous run.
    expect(s.gen.error).toBe("boom");
    expect(s.gen.diagram).toBe("");
    expect(s.gen.done).toBe(true);
    expect(s.running).toBe(false);
  });

  it("sends the source item as the leak-prevention id", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = `  ${LONG_SPEC}  `;
    s.sourceItem = { id: "lissa_bbb", title: "BBB" };
    await s.generate();
    const body = mocks.streamGeneration.mock.calls[0][0];
    expect(body.specification).toBe(LONG_SPEC);
    expect(body.source_item_id).toBe("lissa_bbb");
    expect(body.model).toEqual(s.config!.model);
  });
});

describe("generate store: run-info card dismissal (G18)", () => {
  it("the dismissal survives a reload like the rest of the view", async () => {
    const s = await loadStore();
    s.specification = "spec";
    s.gen = completedGen();
    s.runInfoDismissed = true;
    s.snapshot();

    const r = await loadStore();
    r.restore();
    expect(r.runInfoDismissed).toBe(true);
  });

  it("an older snapshot without the flag starts un-dismissed", async () => {
    storage.session.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ specification: "spec" }),
    );
    const s = await loadStore();
    s.restore();
    expect(s.runInfoDismissed).toBe(false);
  });

  it("a new run re-shows the card", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    s.gen = completedGen();
    s.runInfoDismissed = true;

    await s.generate();

    expect(mocks.streamGeneration).toHaveBeenCalledOnce();
    expect(s.runInfoDismissed).toBe(false);
  });

  it("opening a snapshot view re-shows the card for that record", async () => {
    const s = await loadStore();
    s.init(caps);
    s.runInfoDismissed = true;
    s.loadSnapshot({
      record: {
        id: "g-1",
        config: defaultGenerationConfig(caps),
        diagram: "@startuml\n[A]\n@enduml",
      } as unknown as GenerationRecord,
      savedId: "g-9",
      label: "Saved generation 'x' by alice",
    });
    expect(s.runInfoDismissed).toBe(false);
  });
});

describe("generate store: clear all (C26)", () => {
  it("returns the page to its pristine state, keeping preferences", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    s.sourceItem = { id: "lissa_bbb", title: "BBB" };
    s.specCustom = true;
    s.referenceDiagramId = "v0_base";
    s.savedId = "g-1";
    s.saveOpen = true;
    s.snapshotView = { label: "x", loadedSpec: "y", loadedConfig: null };
    s.gen = completedGen();
    s.config!.decoding.seed = 5;
    s.config!.prompting.few_shot.k = 3;
    s.diagramView = "graph";
    s.autoGenerate = false;

    s.clearAll();

    expect(s.specification).toBe("");
    expect(s.sourceItem).toBeNull();
    expect(s.specCustom).toBe(false);
    expect(s.referenceDiagramId).toBeNull();
    expect(s.gen).toEqual(createGenerationState());
    expect(s.savedId).toBeNull();
    expect(s.saveOpen).toBe(false);
    expect(s.snapshotView).toBeNull();
    expect(s.isDefaultConfig()).toBe(true);
    // Preferences are not session content: they survive the clear.
    expect(s.diagramView).toBe("graph");
    expect(s.autoGenerate).toBe(false);
  });

  it("aborts a running stream and clears everything (one-click escape)", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    s.gen = completedGen();
    let captured: AbortSignal | null = null;
    mocks.streamGeneration.mockImplementationOnce(
      (_body, _onState, signal: AbortSignal) =>
        new Promise((_, reject) => {
          captured = signal;
          signal.addEventListener("abort", () =>
            reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
          );
        }),
    );

    const pending = s.generate();
    expect(s.running).toBe(true);
    s.clearAll();
    await pending;

    expect(captured!.aborted).toBe(true);
    expect(s.running).toBe(false);
    expect(s.specification).toBe("");
    expect(s.gen.diagram).toBe("");
    // The AbortError path leaves no failure trace behind.
    expect(s.gen.error).toBe("");
  });

  it("cancels a pending auto-run countdown", async () => {
    vi.useFakeTimers();
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    s.scheduleAuto();
    expect(s.autoPending).toBe(true);

    s.clearAll();
    expect(s.autoPending).toBe(false);
    expect(s.autoIn).toBe(0);

    vi.advanceTimersByTime(10_000);
    expect(mocks.streamGeneration).not.toHaveBeenCalled();
  });

  it("a cleared page restores clean after a reload", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    s.sourceItem = { id: "lissa_bbb", title: "BBB" };
    s.savedId = "g-1";
    s.gen = completedGen();
    s.diagramView = "graph";
    s.clearAll();
    s.saveConfig();
    s.snapshot();

    const r = await loadStore();
    r.init(caps);
    r.restore();
    expect(r.specification).toBe("");
    expect(r.sourceItem).toBeNull();
    expect(r.savedId).toBeNull();
    expect(r.gen.diagram).toBe("");
    expect(r.isDefaultConfig()).toBe(true);
    // The kept preference round-trips through the snapshot.
    expect(r.diagramView).toBe("graph");
  });
});

describe("generate store: demo pick and Open in Evaluate (G8)", () => {
  it("picking an item captures its first diagram as the reference", async () => {
    const s = await loadStore();
    s.init(caps);
    s.autoGenerate = false;
    s.specCustom = true;
    s.pickDemo(item);
    expect(s.specification).toBe(LONG_SPEC);
    expect(s.sourceItem).toEqual({ id: "lissa_bbb", title: "BigBlueButton" });
    expect(s.referenceDiagramId).toBe("v0_base");
    expect(s.specCustom).toBe(false);
    expect(mocks.toast.info).toHaveBeenCalled();
    expect(mocks.streamGeneration).not.toHaveBeenCalled();
  });

  it("picking an item auto-generates when Auto is on", async () => {
    const s = await loadStore();
    s.init(caps);
    s.pickDemo(item);
    await vi.waitFor(() =>
      expect(mocks.streamGeneration).toHaveBeenCalledTimes(1),
    );
  });

  it("an item without diagrams clears the reference", async () => {
    const s = await loadStore();
    s.autoGenerate = false;
    s.referenceDiagramId = "stale";
    s.pickDemo({ ...item, diagrams: [] });
    expect(s.referenceDiagramId).toBeNull();
  });

  it("hands the candidate, the source item and the reference to Evaluate", async () => {
    const s = await loadStore();
    s.specification = `  ${LONG_SPEC}\n`;
    s.sourceItem = { id: "lissa_bbb", title: "BBB" };
    s.referenceDiagramId = "v1_base";
    s.savedId = "g-7";
    s.gen = completedGen("@startuml\n[C]\n@enduml");
    s.openInEvaluate();

    expect(mocks.goto).toHaveBeenCalledWith("/evaluate?from=generate");
    const { takeEvaluateHandoff } = await import("./handoff");
    expect(takeEvaluateHandoff()).toEqual({
      specification: LONG_SPEC,
      candidate: "@startuml\n[C]\n@enduml",
      sourceItemId: "lissa_bbb",
      referenceDiagramId: "v1_base",
      generationId: "g-7",
    });
  });
});

describe("generate store: save gating", () => {
  it("asks anonymous users to log in, pending users to wait", async () => {
    const s = await loadStore();
    const { authDialog } = await import("./auth-dialog.svelte");

    s.requestSave({ user: null, can_save: false });
    expect(authDialog.open).toBe(true);
    expect(authDialog.mode).toBe("login");
    expect(s.saveOpen).toBe(false);

    s.requestSave({ user: { username: "p" } as never, can_save: false });
    expect(mocks.toast.info).toHaveBeenCalledWith(
      expect.stringContaining("authorization"),
    );
    expect(s.saveOpen).toBe(false);

    s.requestSave({ user: { username: "u" } as never, can_save: true });
    expect(s.saveOpen).toBe(true);
  });
});

describe("generate store: snapshot view (D1)", () => {
  const diagram = "@startuml\n[A] -- B\n@enduml";

  function savedRecord(): GenerationRecord {
    return {
      id: "g-1",
      created_at: "2026-12-01T10:00:00Z",
      config: {
        ...defaultGenerationConfig(caps),
        specification: LONG_SPEC,
      },
      trace: [],
      diagram,
      raw_output: diagram,
      best_effort: false,
    } as unknown as GenerationRecord;
  }

  it("reopens a saved generation without running anything", async () => {
    const s = await loadStore();
    s.init(caps);
    s.loadSnapshot({
      record: savedRecord(),
      savedId: "g-9",
      label: "Saved generation 'x' by alice",
    });
    expect(s.specification).toBe(LONG_SPEC);
    expect(s.gen.done).toBe(true);
    expect(s.gen.diagram).toBe(diagram);
    expect(s.gen.record?.id).toBe("g-1");
    expect(s.running).toBe(false);
    expect(s.savedId).toBe("g-9");
    expect(s.snapshotView?.label).toBe("Saved generation 'x' by alice");
    // The record's request config coerces to the workbench config (the spec lives
    // in `specification`, not in the config object).
    expect(s.config).not.toBeNull();
    expect(s.config?.model.model).toBe(
      defaultGenerationConfig(caps).model.model,
    );
    expect(mocks.streamGeneration).not.toHaveBeenCalled();
  });

  it("aborts an in-flight stream", async () => {
    const s = await loadStore();
    s.init(caps);
    s.specification = LONG_SPEC;
    mocks.streamGeneration.mockReturnValue(new Promise(() => {}));
    void s.generate();
    await vi.waitFor(() => expect(s.running).toBe(true));
    s.loadSnapshot({ record: savedRecord(), savedId: null, label: "x" });
    expect(s.running).toBe(false);
    expect(s.gen.diagram).toBe(diagram);
    expect(s.snapshotView).not.toBeNull();
  });

  it("keeps the banner across a reload (snapshotView + config ride along)", async () => {
    const s = await loadStore();
    s.init(caps);
    s.loadSnapshot({ record: savedRecord(), savedId: "g-9", label: "keep me" });
    s.snapshot();
    const s2 = await loadStore();
    s2.init(caps);
    s2.restore();
    expect(s2.snapshotView?.label).toBe("keep me");
    expect(s2.specification).toBe(LONG_SPEC);
    expect(s2.gen.diagram).toBe(diagram);
    s2.syncSnapshotView();
    expect(s2.snapshotView?.label).toBe("keep me"); // no deviation after the reload
  });

  it("drops the banner with a toast when the spec deviates", async () => {
    const s = await loadStore();
    s.init(caps);
    s.loadSnapshot({ record: savedRecord(), savedId: null, label: "x" });
    s.specification = "something else";
    s.syncSnapshotView();
    expect(s.snapshotView).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "You are no longer viewing the snapshot.",
    );
  });

  it("drops the banner when the config deviates", async () => {
    const s = await loadStore();
    s.init(caps);
    s.loadSnapshot({ record: savedRecord(), savedId: null, label: "x" });
    s.config!.model.model = "some-other-model"; // in-place mutation, like the form
    s.syncSnapshotView();
    expect(s.snapshotView).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalled();
  });

  it("exit clears the banner without a toast and keeps the content", async () => {
    const s = await loadStore();
    s.init(caps);
    s.loadSnapshot({ record: savedRecord(), savedId: null, label: "x" });
    s.exitSnapshot();
    expect(s.snapshotView).toBeNull();
    expect(s.gen.diagram).toBe(diagram);
    expect(mocks.toast.info).not.toHaveBeenCalled();
  });

  it("a new run clears the banner with a toast", async () => {
    const s = await loadStore();
    s.init(caps);
    s.loadSnapshot({ record: savedRecord(), savedId: "g-9", label: "x" });
    await s.generate();
    expect(s.snapshotView).toBeNull();
    expect(s.savedId).toBeNull();
    expect(mocks.toast.info).toHaveBeenCalledWith(
      "You are no longer viewing the snapshot.",
    );
  });
});
