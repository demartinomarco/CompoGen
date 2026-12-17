/**
 * Page state of the Generate workbench, at module scope so it survives
 * client-side navigation: switching tabs — even mid-generation — and back
 * keeps everything intact, and an in-flight stream keeps running in the
 * background (Stop or a new generation still abort it).
 *
 * The non-streaming parts are snapshotted to sessionStorage so a reload of the
 * tab restores them; a reload never resurrects an interrupted stream (`gen`
 * and `running` start fresh). The config is persisted separately to
 * localStorage (`saveConfig`, called by the page's effect).
 *
 * SSR-safe via `getGenerateState()`: the browser keeps one singleton (state
 * survives navigation), the server creates a fresh instance per request —
 * module state must never be shared across requests. Client-state rehydration
 * (sessionStorage snapshot, saved config) happens in `restore()`, called from
 * the page's onMount, never during the render pass.
 */
import { browser } from "$app/environment";
import { goto } from "$app/navigation";
import {
  coerceConfig,
  defaultMaxTokens,
  defaultGenerationConfig,
  findModel,
  normalizeConfig,
  validateConfig,
  type GenerationConfig,
} from "$lib/config/constraints";
import {
  createGenerationState,
  failureState,
  streamGeneration,
  type GenerationState,
} from "$lib/generation/stream";
import {
  setEvaluateHandoff,
  type GenerateSnapshotHandoff,
} from "$lib/stores/handoff";
import { authDialog } from "$lib/stores/auth-dialog.svelte";
import { api, unwrap } from "$lib/api/client";
import { deepEqual } from "$lib/utils";
import type {
  CapabilitiesResponse,
  GenerationRequest,
  ItemDetail,
  MetricsCatalog,
  SessionInfo,
} from "$lib/api/schema";
import { toast } from "svelte-sonner";

/** Bumped when the defaults change, so browsers pick up the new defaults once. */
const CONFIG_KEY = "compogen.generate.config.v2";
const SNAPSHOT_KEY = "compogen.generate.session.v1";
const AUTO_DELAY_MS = 2500;
const AUTO_MIN_LENGTH = 40;

type SourceItem = { id: string; title: string } | null;

/** D1: the page shows a saved generation as a finished result ("snapshot view").
 *  The loaded spec/config are kept for the deviation check: any edit drops the
 *  banner (the content stays, but it is no longer the snapshot). */
type SnapshotView = {
  label: string;
  loadedSpec: string;
  loadedConfig: GenerationConfig | null;
};

class GenerateState {
  /** From GET /v1/capabilities (null while the backend is unavailable). */
  caps: CapabilitiesResponse | null = $state(null);
  /** From GET /v1/metrics; seeded by `init` for validateConfig's default-suite
   * check (the agent metrics that need a reference diagram). */
  metricsCatalog: MetricsCatalog | null = $state(null);

  specification = $state("");
  sourceItem = $state<SourceItem>(null);
  /**
   * The spec was edited by hand (G1): the item combobox shows "Custom"
   * instead of the item, but `sourceItem` stays — it is the leak-prevention
   * source (the item is excluded from few-shot/RAG/agent search).
   */
  specCustom = $state(false);
  /**
   * Reference diagram for the Evaluate handoff (G8): the first diagram of
   * the picked source item. Captured at pick time so the Evaluate page does
   * not have to choose the reference implicitly after navigation.
   */
  referenceDiagramId = $state<string | null>(null);
  /** Seeded once by `init`; the page asserts non-null after the sync init. */
  config = $state<GenerationConfig | null>(null);
  panelOpen = $state(false);
  /** G18: dismissing the "From the last generation" card hides it until the
   * next run replaces the run info. Lives here rather than in the form so the
   * dismissal survives panel toggles — the form unmounts while the panel is
   * closed — and rides along in the snapshot like panelOpen does. */
  runInfoDismissed = $state(false);
  #autoGenerate = $state(true);
  /** Turning Auto off mid-countdown also clears the pending chip (G15). */
  get autoGenerate() {
    return this.#autoGenerate;
  }
  set autoGenerate(value: boolean) {
    this.#autoGenerate = value;
    if (!value) this.cancelAuto();
  }
  showSteps = $state(true);
  saveOpen = $state(false);
  savedId = $state<string | null>(null);
  diagramView = $state<"code" | "image" | "graph">("image");
  /** D1: set while the page shows a saved generation as a finished result. */
  snapshotView = $state<SnapshotView | null>(null);

  gen = $state<GenerationState>(createGenerationState());
  /** Incremented on every generate() call; components key per-run state on it (G10). */
  runId = $state(0);
  running = $state(false);

  /** G15: the auto-generation debounce is visible while it runs — the
   *  Output header shows an "auto in Ns" chip instead of silence. */
  autoPending = $state(false);
  /** Whole seconds left until the debounce fires (ticker-driven). */
  autoIn = $state(0);

  // Non-reactive machinery, never read by the template.
  private controller: AbortController | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private autoTicker: ReturnType<typeof setInterval> | null = null;
  private lastRequestKey = "";
  private initialized = false;
  /** True once `restore()` rehydrated the client state; the page's effects wait
   *  for it so they never write pre-restore state over storage. */
  restored = $state(false);
  /** The savedId `validateSaved` already checked (avoids re-fetching on every mount). */
  private validatedSaved: string | null = null;

  /**
   * One-shot seeding on the page's first render (also runs during SSR — see
   * `getGenerateState`): capabilities, the metrics catalog and the canonical
   * default config — all pure, no storage. The saved config (localStorage) and
   * the sessionStorage snapshot are rehydrated later, in `restore()`
   * (client, onMount), so the server HTML and the hydration pass agree.
   */
  init(
    caps: CapabilitiesResponse | null,
    metrics: MetricsCatalog | null = null,
  ) {
    if (this.initialized) return;
    this.initialized = true;
    this.caps = caps;
    this.metricsCatalog = metrics;
    this.config = defaultGenerationConfig(caps);
  }

  /**
   * One-shot client rehydration after the page mounts (called from onMount):
   * the sessionStorage snapshot (everything but the streaming state) and —
   * unless a snapshot view is up (D1: the view's config rides along and wins
   * over localStorage, so the deviation check still matches after the reload)
   * — the saved config from localStorage.
   */
  restore() {
    if (this.restored) return;
    this.restored = true;
    try {
      const raw = sessionStorage.getItem(SNAPSHOT_KEY);
      if (raw) {
        const s = JSON.parse(raw) as Record<string, unknown>;
        if (typeof s.specification === "string")
          this.specification = s.specification;
        if (s.sourceItem === null || typeof s.sourceItem === "object")
          this.sourceItem = (s.sourceItem as SourceItem) ?? null;
        if (typeof s.specCustom === "boolean") this.specCustom = s.specCustom;
        if (
          s.referenceDiagramId === null ||
          typeof s.referenceDiagramId === "string"
        )
          this.referenceDiagramId =
            (s.referenceDiagramId as string | null) ?? null;
        if (typeof s.savedId === "string") this.savedId = s.savedId;
        if (
          s.diagramView === "code" ||
          s.diagramView === "image" ||
          s.diagramView === "graph"
        )
          this.diagramView = s.diagramView;
        if (s.gen && typeof s.gen === "object")
          this.gen = {
            ...createGenerationState(),
            ...(s.gen as GenerationState),
          };
        if (typeof s.panelOpen === "boolean") this.panelOpen = s.panelOpen;
        if (typeof s.runInfoDismissed === "boolean")
          this.runInfoDismissed = s.runInfoDismissed;
        const sv = s.snapshotView as Record<string, unknown> | null | undefined;
        if (
          sv &&
          typeof sv.label === "string" &&
          typeof sv.loadedSpec === "string" &&
          (sv.loadedConfig === null || typeof sv.loadedConfig === "object")
        ) {
          this.snapshotView = sv as unknown as SnapshotView;
          this.config = this.snapshotView.loadedConfig;
        }
      }
    } catch {
      /* corrupt snapshot */
    }
    // D1: while a snapshot view is up, its config is the live one; seeding from
    // localStorage would deviate from it and kill the banner on reload.
    if (this.snapshotView) return;
    try {
      const saved = localStorage.getItem(CONFIG_KEY);
      if (saved) {
        const config = coerceConfig(
          normalizeConfig(JSON.parse(saved), this.caps),
          this.caps,
        ).config;
        const model = findModel(
          this.caps,
          config.model.host,
          config.model.model,
        );
        if (model) {
          // G12: configs saved before the default output cap carry the old prefill (the whole
          // context); move them to the cap.
          if (
            model.context_size != null &&
            config.decoding.max_tokens === model.context_size
          )
            config.decoding.max_tokens = defaultMaxTokens(config, this.caps);
          this.config = config;
        }
      }
    } catch {
      /* ignore a corrupt saved config */
    }
  }

  // -- Derived reads (called from the page's $derived) --

  violations() {
    return this.config
      ? validateConfig(this.config, this.caps, this.metricsCatalog)
      : [];
  }

  model() {
    return this.config
      ? findModel(this.caps, this.config.model.host, this.config.model.model)
      : null;
  }

  canGenerate() {
    return (
      this.config !== null &&
      this.specification.trim().length > 0 &&
      this.violations().length === 0
    );
  }

  hasResult() {
    return Boolean(this.gen.diagram);
  }

  /** Canonical defaults, coerced like a saved config (reset target, C3). */
  defaultConfig() {
    return coerceConfig(defaultGenerationConfig(this.caps), this.caps).config;
  }

  isDefaultConfig() {
    return this.config !== null && deepEqual(this.config, this.defaultConfig());
  }

  // -- Actions --

  restoreDefaults() {
    // Fresh copy: the config form may mutate the bound config in place.
    this.config = structuredClone(this.defaultConfig());
  }

  /** Persists the config to localStorage; called by the page's effect. */
  saveConfig() {
    if (!this.config) return;
    try {
      localStorage.setItem(CONFIG_KEY, JSON.stringify(this.config));
    } catch {
      /* storage unavailable */
    }
  }

  /** Snapshots the non-streaming state to sessionStorage; page effect. */
  snapshot() {
    try {
      sessionStorage.setItem(
        SNAPSHOT_KEY,
        JSON.stringify({
          specification: this.specification,
          sourceItem: this.sourceItem,
          specCustom: this.specCustom,
          referenceDiagramId: this.referenceDiagramId,
          savedId: this.savedId,
          diagramView: this.diagramView,
          panelOpen: this.panelOpen,
          runInfoDismissed: this.runInfoDismissed,
          // Only a completed result is snapshotted: a reload never
          // resurrects an interrupted stream (C1).
          gen: this.gen.done && this.gen.diagram ? this.gen : null,
          // D1: the snapshot view (label + loaded values) survives the reload too.
          snapshotView: this.snapshotView,
        }),
      );
    } catch {
      /* storage unavailable */
    }
  }

  // -- Snapshot view (D1) ------------------------------------------------------------------

  /**
   * Reopens a saved generation as a finished result: the record becomes the current
   * output and its config the current config, without running anything. Any in-flight
   * stream is aborted; the banner ("Viewing snapshot: …") stays until the spec or the
   * config deviates ({@link syncSnapshotView}), a new run starts, or {@link exitSnapshot}.
   */
  loadSnapshot(handoff: GenerateSnapshotHandoff) {
    this.cancelAuto();
    this.controller?.abort();
    this.controller = null;
    this.running = false;
    const record = handoff.record;
    this.specification = record.config?.specification ?? "";
    // The record carries only the source item id; the title is not part of it.
    this.sourceItem = null;
    this.specCustom = false;
    this.referenceDiagramId = null;
    // G18: the viewed record carries its own run info; a dismissal from an
    // earlier run must not hide it.
    this.runInfoDismissed = false;
    this.gen = {
      ...createGenerationState(),
      record,
      steps: (record.trace ?? []) as GenerationState["steps"],
      diagram: record.diagram ?? "",
      output: record.raw_output ?? "",
      adjustments: record.adjustments ?? [],
      excludedItemIds: record.excluded_item_ids ?? [],
      examples: record.examples ?? [],
      tokenUsage: record.token_usage ?? null,
      stopReason: record.stop_reason ?? null,
      outputRule: record.output_rule ?? null,
      config: record.config ?? null,
      status: record.best_effort ? "Done (best-effort diagram)" : "Done",
      done: true,
    };
    this.config = record.config
      ? coerceConfig(normalizeConfig(record.config, this.caps), this.caps)
          .config
      : this.config;
    this.savedId = handoff.savedId;
    this.validatedSaved = null;
    this.lastRequestKey = "";
    this.snapshotView = {
      label: handoff.label,
      loadedSpec: this.specification,
      // $state.snapshot, not structuredClone: `this.config` is a reactive proxy
      // whose Chrome structuredClone throws DataCloneError on (Node tolerates it).
      loadedConfig: $state.snapshot(this.config),
    };
  }

  /** Exit button: leaves the snapshot view; the loaded content stays. */
  exitSnapshot() {
    this.snapshotView = null;
  }

  /** Page effect: drops the banner as soon as the user edits the spec or config —
   *  the content stays, but it is no longer "the snapshot". */
  syncSnapshotView() {
    if (!this.snapshotView) return;
    const deviated =
      this.specification !== this.snapshotView.loadedSpec ||
      !deepEqual(this.config, this.snapshotView.loadedConfig);
    if (deviated) {
      this.snapshotView = null;
      toast.info("You are no longer viewing the snapshot.");
    }
  }

  private requestBody(): GenerationRequest | null {
    const config = this.config;
    if (!config) return null;
    return {
      specification: this.specification.trim(),
      source_item_id: this.sourceItem?.id ?? null,
      exclude_item_ids: [],
      ...$state.snapshot(config),
    };
  }

  async generate() {
    this.cancelAuto();
    if (!this.canGenerate()) return;
    const body = this.requestBody();
    if (!body) return;
    this.controller?.abort();
    const current = new AbortController();
    this.controller = current;
    this.lastRequestKey = JSON.stringify(body);
    this.running = true;
    this.savedId = null;
    // D1: a new run supersedes the snapshot view (the banner would be a lie).
    if (this.snapshotView) {
      this.snapshotView = null;
      toast.info("You are no longer viewing the snapshot.");
    }
    // A new run starts from a blank slate: the catch path can then never
    // merge a previous run's steps or diagram into the error state (G9).
    this.gen = createGenerationState();
    // G18: the new run's run info is new information — the card re-shows.
    this.runInfoDismissed = false;
    this.runId++;
    try {
      await streamGeneration(
        body,
        (state) => {
          if (this.controller === current) this.gen = state;
        },
        current.signal,
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError" && this.controller === current) {
        this.gen = failureState(this.gen, (e as Error).message);
      }
    } finally {
      if (this.controller === current) {
        this.running = false;
        this.controller = null;
      }
    }
  }

  stop() {
    this.cancelAuto();
    this.controller?.abort();
    this.controller = null;
    this.running = false;
    this.gen = { ...this.gen, status: "Stopped", done: true };
  }

  /** C26: return the page to its pristine state — inputs, outputs and
   * settings. Preferences are kept: `diagramView` and `autoGenerate` (the
   * viewer tab and the Auto toggle) are not session content. A running stream
   * is aborted first — `stop()` cancels the model call server-side too (G14) —
   * so this is a one-click escape. Nothing is deleted server-side: saved
   * generations live on /data; only the page's `savedId` goes away. */
  clearAll() {
    this.stop();
    this.specification = "";
    this.sourceItem = null;
    this.specCustom = false;
    this.referenceDiagramId = null;
    this.gen = createGenerationState();
    this.savedId = null;
    this.saveOpen = false;
    this.snapshotView = null;
    this.runInfoDismissed = false;
    // The auto-run dedup key would otherwise suppress the countdown when the
    // same spec is typed again after a clear.
    this.lastRequestKey = "";
    this.restoreDefaults();
  }

  /** Debounced auto-generation: fires once the user stops typing. The
   *  countdown is exposed (autoPending/autoIn) so the UI can show it. */
  scheduleAuto() {
    this.cancelAuto();
    if (!this.autoGenerate) return;
    this.autoPending = true;
    this.autoIn = Math.ceil(AUTO_DELAY_MS / 1000);
    const started = Date.now();
    this.autoTicker = setInterval(() => {
      this.autoIn = Math.max(
        1,
        Math.ceil((AUTO_DELAY_MS - (Date.now() - started)) / 1000),
      );
    }, 250);
    this.timer = setTimeout(() => {
      this.cancelAuto();
      if (this.specification.trim().length < AUTO_MIN_LENGTH) return;
      if (JSON.stringify(this.requestBody()) === this.lastRequestKey) return;
      void this.generate();
    }, AUTO_DELAY_MS);
  }

  /** Clears the pending auto-generation (fired, cancelled, or superseded). */
  cancelAuto() {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    if (this.autoTicker) {
      clearInterval(this.autoTicker);
      this.autoTicker = null;
    }
    this.autoPending = false;
    this.autoIn = 0;
  }

  pickDemo(item: ItemDetail) {
    this.specification = item.specification;
    this.sourceItem = { id: item.item_id, title: item.title };
    this.referenceDiagramId = item.diagrams[0]?.diagram_id ?? null;
    this.specCustom = false;
    toast.info(`Loaded ${item.title}`);
    if (this.autoGenerate) void this.generate();
  }

  openInEvaluate() {
    setEvaluateHandoff({
      specification: this.specification.trim(),
      candidate: this.gen.diagram,
      sourceItemId: this.sourceItem?.id ?? null,
      referenceDiagramId: this.referenceDiagramId,
      generationId: this.savedId,
    });
    void goto("/evaluate?from=generate");
  }

  requestSave(session: SessionInfo) {
    if (!session.user) {
      authDialog.show("login", "Log in to save generations.");
      return;
    }
    if (!session.can_save) {
      toast.info(
        "Your account is waiting for authorization by an administrator.",
      );
      return;
    }
    this.saveOpen = true;
  }

  /**
   * Drops `savedId` when the saved generation no longer exists (deleted on the Data page,
   * in another tab or session). Without this check a stale id keeps the button stuck on
   * "Saved" and makes feedback fail with 404; only an explicit 404 clears it, so a
   * transient error never re-enables Save by accident.
   */
  async validateSaved() {
    const id = this.savedId;
    if (!id || this.validatedSaved === id) return;
    this.validatedSaved = id;
    try {
      unwrap(
        await api.GET("/v1/generations/{generation_id}", {
          params: { path: { generation_id: id } },
        }),
      );
    } catch (e) {
      if ((e as { status?: number }).status === 404 && this.savedId === id) {
        this.savedId = null;
        toast.info("The saved generation no longer exists.");
      }
    }
  }
}

let clientInstance: GenerateState | null = null;

/**
 * One instance per context: a module-level singleton in the browser, so the
 * state survives client-side navigation (the reason this store exists), and a
 * fresh instance per SSR request — module state would otherwise be shared
 * across requests on the server. The SSR instance is never serialized: the
 * client creates its own and rehydrates from storage in `restore()`.
 */
export function getGenerateState(): GenerateState {
  if (browser) return (clientInstance ??= new GenerateState());
  return new GenerateState();
}
