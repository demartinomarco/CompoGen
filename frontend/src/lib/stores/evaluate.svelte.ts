/**
 * Page state of the Evaluate workbench, at module scope so it survives
 * client-side navigation (see `generate.svelte.ts` for the pattern). A running
 * evaluation keeps going when you switch tabs; the report is there when you
 * come back.
 *
 * Non-streaming state is snapshotted to sessionStorage (cleared when the tab
 * closes); `running`/`saving` start fresh on a reload.
 *
 * SSR-safe via `getEvaluateState()`: the browser keeps one singleton (state
 * survives navigation), the server creates a fresh instance per request —
 * module state must never be shared across requests. Rehydration happens in
 * `restore()`, called from the page's onMount, never during the render pass.
 */
import { browser } from "$app/environment";
import { api, unwrap, getItem } from "$lib/api/client";
import {
  defaultEvaluationConfig,
  type EvaluationConfig,
} from "$lib/components/config/EvaluationConfigForm.svelte";
import type {
  EvaluateHandoff,
  EvaluationSnapshotHandoff,
} from "$lib/stores/handoff";
import { authDialog } from "$lib/stores/auth-dialog.svelte";
import { deepEqual } from "$lib/utils";
import type {
  EvaluationReport,
  EvaluationRequest,
  ItemDetail,
  ItemDiagram,
  SessionInfo,
} from "$lib/api/schema";
import { toast } from "svelte-sonner";
import { streamEvaluation } from "$lib/evaluation/stream";

const SNAPSHOT_KEY = "compogen.evaluate.session.v1";

/** Which expert diagram the reference text came from (null once edited). */
type ReferenceOrigin = { itemId: string; diagramId: string; content: string };

/** D2: the page shows a saved evaluation as a finished report ("snapshot view").
 *  The loaded inputs are kept for the deviation check: any edit drops the
 *  banner (the content stays, but it is no longer the snapshot). */
type SnapshotView = {
  label: string;
  loadedSpec: string;
  loadedCandidate: string;
  loadedReference: string;
  loadedConfig: EvaluationConfig;
};

class EvaluateState {
  specification = $state("");
  candidate = $state("");
  sourceItem = $state<ItemDetail | null>(null);
  /** The source item's variant diagrams (rename/shuffle/…), fetched on demand:
   * the search index — and therefore the item endpoint's default answer —
   * carries base diagrams only. The reference picker offers them for
   * single-base items (review); empty until loaded. */
  sourceVariants = $state<ItemDiagram[]>([]);
  /** Saved generation the evaluation is linked to (Generate → Evaluate handoff). */
  generationId = $state<string | null>(null);
  generationName = $state<string | null>(null);

  /** Reference: a dataset diagram (sent by id while unchanged) or pasted text. */
  showReference = $state(false);
  reference = $state("");
  referenceOrigin = $state<ReferenceOrigin | null>(null);

  config = $state<EvaluationConfig>(defaultEvaluationConfig());
  panelOpen = $state(false);
  /** Viewer tab of each diagram pane (Code/Image/Graph). */
  candidateView = $state<"code" | "image" | "graph">("code");
  referenceView = $state<"code" | "image" | "graph">("code");

  report = $state<EvaluationReport | null>(null);
  /** JSON of the request the current report was produced from (staleness check). */
  evaluatedKey = $state("");
  running = $state(false);
  /** E2: metrics of the running evaluation that have not reported yet. */
  pendingMetrics = $state<string[]>([]);
  error = $state("");
  savedEvaluationId = $state<string | null>(null);
  saving = $state(false);
  /** D2: set while the page shows a saved evaluation as a finished report. */
  snapshotView = $state<SnapshotView | null>(null);

  /** True once `restore()` rehydrated the client state; the page's effects wait
   *  for it so they never write pre-restore state over storage. */
  restored = $state(false);

  /**
   * One-shot client rehydration after the page mounts (called from onMount,
   * never during the render pass, so server HTML and hydration agree): the
   * sessionStorage snapshot — everything but the streaming state. The D2
   * snapshot view's config rides along and wins over the restored one, so the
   * deviation check still matches after the reload.
   */
  restore() {
    if (this.restored) return;
    this.restored = true;
    try {
      const raw = sessionStorage.getItem(SNAPSHOT_KEY);
      if (!raw) return;
      const s = JSON.parse(raw) as Record<string, unknown>;
      if (typeof s.specification === "string")
        this.specification = s.specification;
      if (typeof s.candidate === "string") this.candidate = s.candidate;
      if (s.sourceItem === null || typeof s.sourceItem === "object")
        this.sourceItem = (s.sourceItem as ItemDetail) ?? null;
      if (Array.isArray(s.sourceVariants))
        this.sourceVariants = s.sourceVariants as ItemDiagram[];
      if (typeof s.generationId === "string")
        this.generationId = s.generationId;
      if (typeof s.generationName === "string")
        this.generationName = s.generationName;
      if (typeof s.reference === "string") this.reference = s.reference;
      if (s.referenceOrigin === null || typeof s.referenceOrigin === "object")
        this.referenceOrigin = (s.referenceOrigin as ReferenceOrigin) ?? null;
      if (typeof s.showReference === "boolean")
        this.showReference = s.showReference;
      if (
        s.candidateView === "code" ||
        s.candidateView === "image" ||
        s.candidateView === "graph"
      )
        this.candidateView = s.candidateView;
      if (
        s.referenceView === "code" ||
        s.referenceView === "image" ||
        s.referenceView === "graph"
      )
        this.referenceView = s.referenceView;
      if (s.config && typeof s.config === "object")
        this.config = {
          ...defaultEvaluationConfig(),
          ...s.config,
        } as EvaluationConfig;
      if (typeof s.panelOpen === "boolean") this.panelOpen = s.panelOpen;
      if (s.report && typeof s.report === "object")
        this.report = s.report as EvaluationReport;
      if (typeof s.evaluatedKey === "string")
        this.evaluatedKey = s.evaluatedKey;
      if (typeof s.savedEvaluationId === "string")
        this.savedEvaluationId = s.savedEvaluationId;
      const sv = s.snapshotView as Record<string, unknown> | null | undefined;
      if (
        sv &&
        typeof sv.label === "string" &&
        typeof sv.loadedSpec === "string" &&
        typeof sv.loadedCandidate === "string" &&
        typeof sv.loadedReference === "string" &&
        sv.loadedConfig &&
        typeof sv.loadedConfig === "object"
      ) {
        this.snapshotView = sv as unknown as SnapshotView;
        this.config = this.snapshotView.loadedConfig;
      }
    } catch {
      /* corrupt snapshot */
    }
  }

  // -- Derived reads (called from the page's $derived) --

  hasReference() {
    // F3: the reference exists independently of the card's collapsed state —
    // showReference only controls the chevron, not whether a reference is set.
    return this.reference.trim().length > 0;
  }

  /** The request the Evaluate button sends; also the staleness baseline. */
  request(): EvaluationRequest {
    return {
      candidate: this.candidate.trim(),
      specification: this.specification.trim() || null,
      source_item_id: this.sourceItem?.item_id ?? null,
      reference: this.hasReference()
        ? this.referenceOrigin &&
          this.referenceOrigin.content.trim() === this.reference.trim()
          ? {
              item_id: this.referenceOrigin.itemId,
              diagram_id: this.referenceOrigin.diagramId,
            }
          : { text: this.reference }
        : null,
      metrics: this.config.metrics,
      judge_model: this.config.judge_model,
      embedding_model: this.config.embedding_model,
      heuristics: this.config.heuristics,
    };
  }

  isDefaultConfig() {
    return deepEqual(this.config, defaultEvaluationConfig());
  }

  // -- Actions --

  restoreDefaults() {
    this.config = defaultEvaluationConfig();
  }

  /** C26: return the page to its pristine state — inputs, report and
   * settings. Preferences are kept (`candidateView`/`referenceView` and the
   * panel toggle). A running evaluation has no abort path, so the page keeps
   * the button disabled while `running`. Nothing is deleted server-side:
   * saved evaluations live on /data; only the page's `savedEvaluationId`
   * goes away. */
  clearAll() {
    this.specification = "";
    this.candidate = "";
    this.sourceItem = null;
    this.sourceVariants = [];
    this.generationId = null;
    this.generationName = null;
    this.showReference = false;
    this.reference = "";
    this.referenceOrigin = null;
    this.report = null;
    this.evaluatedKey = "";
    this.error = "";
    this.pendingMetrics = [];
    this.savedEvaluationId = null;
    this.snapshotView = null;
    this.restoreDefaults();
  }

  /** Snapshots to sessionStorage; called by the page's effect. */
  snapshot() {
    try {
      sessionStorage.setItem(
        SNAPSHOT_KEY,
        JSON.stringify({
          specification: this.specification,
          candidate: this.candidate,
          sourceItem: this.sourceItem,
          sourceVariants: this.sourceVariants,
          generationId: this.generationId,
          generationName: this.generationName,
          showReference: this.showReference,
          reference: this.reference,
          referenceOrigin: this.referenceOrigin,
          config: this.config,
          panelOpen: this.panelOpen,
          candidateView: this.candidateView,
          referenceView: this.referenceView,
          // A partial report (still streaming) is not kept across reloads.
          report: this.running ? null : this.report,
          evaluatedKey: this.running ? "" : this.evaluatedKey,
          savedEvaluationId: this.savedEvaluationId,
          // D2: the snapshot view (label + loaded values) survives the reload too.
          snapshotView: this.snapshotView,
        }),
      );
    } catch {
      /* storage unavailable */
    }
  }

  // -- Snapshot view (D2) ------------------------------------------------------------------

  /**
   * Reopens a saved evaluation as a finished report: inputs, config and the report
   * itself are restored from the stored request, without running anything. Any id
   * reference (source item / reference diagram) is resolved back to its item so the
   * page shows the same text. The banner ("Viewing snapshot: …") stays until the
   * inputs or the config deviate ({@link syncSnapshotView}), a new run starts, or
   * {@link exitSnapshot}.
   */
  async loadSnapshot(handoff: EvaluationSnapshotHandoff) {
    // Replace any previous view without the deviation toast.
    this.snapshotView = null;
    const req = handoff.evaluation.report.request;
    this.specification = req.specification ?? "";
    this.candidate = req.candidate ?? "";
    this.generationId = handoff.evaluation.generation_id ?? null;
    this.generationName = null;
    this.report = handoff.evaluation.report;
    this.error = "";
    this.pendingMetrics = [];
    this.savedEvaluationId = handoff.savedId;
    // Config from the request that produced the report, so the page is coherent
    // (no "inputs changed" badge) and the deviation check has a baseline.
    this.config = {
      ...defaultEvaluationConfig(),
      metrics: req.metrics ?? null,
      judge_model: req.judge_model ?? null,
      embedding_model: req.embedding_model ?? null,
      heuristics: req.heuristics === "all" ? "all" : "default",
    };
    // Reference + source item: resolve ids back to text where possible.
    this.referenceOrigin = null;
    this.reference = "";
    this.showReference = false;
    this.sourceItem = null;
    const refItemId = req.reference?.item_id ?? null;
    const itemId = refItemId ?? req.source_item_id ?? null;
    if (itemId) {
      try {
        const item = await getItem(itemId);
        this.sourceItem = item;
        if (refItemId) {
          const diagram =
            item.diagrams.find(
              (d) => d.diagram_id === req.reference?.diagram_id,
            ) ?? item.diagrams[0];
          if (diagram) this.setReferenceFromItem(item, diagram.diagram_id);
        }
      } catch {
        this.sourceItem = null;
      }
    }
    if (req.reference?.text) {
      // Restored reference, card stays collapsed (F3): the chevron opens it.
      this.reference = req.reference.text;
    }
    // Staleness baseline: whatever request() now builds from the restored state.
    this.evaluatedKey = JSON.stringify(this.request());
    this.snapshotView = {
      label: handoff.label,
      loadedSpec: this.specification,
      loadedCandidate: this.candidate,
      loadedReference: this.reference,
      // $state.snapshot, not structuredClone: `this.config` is a reactive proxy
      // whose Chrome structuredClone throws DataCloneError on (Node tolerates it).
      loadedConfig: $state.snapshot(this.config),
    };
  }

  /** Exit button: leaves the snapshot view; the loaded content stays. */
  exitSnapshot() {
    this.snapshotView = null;
  }

  /** Page effect: drops the banner as soon as the user edits an input or the
   *  config — the content stays, but it is no longer "the snapshot". */
  syncSnapshotView() {
    if (!this.snapshotView) return;
    const sv = this.snapshotView;
    const deviated =
      this.specification !== sv.loadedSpec ||
      this.candidate !== sv.loadedCandidate ||
      this.reference !== sv.loadedReference ||
      !deepEqual(this.config, sv.loadedConfig);
    if (deviated) {
      this.snapshotView = null;
      toast.info("You are no longer viewing the snapshot.");
    }
  }

  /**
   * Applies a Generate/Search handoff; a new diagram invalidates old results.
   * Resolves once the source item — and therefore the reference diagram — is
   * settled, so callers can evaluate exactly once with everything in place.
   */
  async applyHandoff(handoff: EvaluateHandoff) {
    this.specification = handoff.specification;
    this.candidate = handoff.candidate;
    this.generationId = handoff.generationId;
    this.generationName = handoff.generationName ?? null;
    this.report = null;
    this.evaluatedKey = "";
    this.error = "";
    this.savedEvaluationId = null;
    if (handoff.sourceItemId) {
      try {
        const item = await getItem(handoff.sourceItemId);
        this.sourceItem = item;
        await this.loadSourceVariants(item.item_id);
        // The reference diagram is chosen at generation time (G8); fall
        // back to the first diagram for handoffs without one. Variants are
        // in the pool: a generation may reference one.
        const pool = this.referenceOptions();
        const diagram =
          pool.find((d) => d.diagram_id === handoff.referenceDiagramId) ??
          pool[0];
        if (diagram) this.setReferenceFromItem(item, diagram.diagram_id);
      } catch {
        this.sourceItem = null;
      }
    }
  }

  setReferenceFromItem(item: ItemDetail, diagramId: string) {
    // The pool covers the variants as well: they are reference candidates too
    // (calibration compares a base against its shuffle_rename), and the picker
    // lists them for single-base items.
    const diagram = [...item.diagrams, ...this.sourceVariants].find(
      (d) => d.diagram_id === diagramId,
    );
    if (!diagram) return;
    this.reference = diagram.content;
    this.referenceOrigin = {
      itemId: item.item_id,
      diagramId,
      content: diagram.content,
    };
    // F3: setting the source never flips the chevron — the card is expanded
    // already when the select is reachable, and pickDemo keeps it collapsed.
  }

  /** Loads the item's variant diagrams (rename/shuffle/…) from the gateway:
   * the item endpoint answers base diagrams only unless asked otherwise.
   * Failures leave the picker with the base diagrams it already has. */
  async loadSourceVariants(itemId: string) {
    try {
      const full = await getItem(itemId, { includeVariants: true });
      this.sourceVariants = full.diagrams.filter(
        (d) => !d.diagram_id.endsWith("_base"),
      );
    } catch {
      this.sourceVariants = [];
    }
  }

  /** Every diagram the reference picker may offer for the current source. */
  referenceOptions(): ItemDiagram[] {
    return [...(this.sourceItem?.diagrams ?? []), ...this.sourceVariants];
  }

  /** Demo: v0 as "generated"; the reference is the item's v1 architecture when it has one
   *  (SE II items carry two expert diagrams), otherwise the v0 shuffle_rename variant —
   *  LiSSA items have a single architecture whose shuffled/renamed variant stands in.
   *  Variants are fetched here: the item endpoint's default answer is base-only. */
  async pickDemo(item: ItemDetail) {
    this.sourceItem = item;
    this.specification = item.specification;
    this.generationId = null;
    this.generationName = null;
    this.candidate = item.diagrams[0]?.content ?? "";
    this.sourceVariants = [];
    await this.loadSourceVariants(item.item_id);
    const v1 = item.diagrams.find(
      (d) => d.diagram_id === "v1" || d.diagram_id.startsWith("v1_"),
    );
    const reference =
      v1 ??
      this.referenceOptions().find((d) =>
        d.diagram_id.endsWith("_shuffle_rename"),
      );
    if (reference) {
      this.setReferenceFromItem(item, reference.diagram_id);
    } else {
      this.reference = "";
      this.referenceOrigin = null;
    }
    this.report = null;
    toast.info(
      reference
        ? `${item.title}: architecture v0 vs ${v1 ? "v1" : "shuffle_rename"} (reference)`
        : `${item.title}: one architecture (no reference)`,
    );
  }

  removeReference() {
    // F3: clearing the reference keeps the card's expanded state — the empty
    // well stays open for pasting a new reference in.
    this.reference = "";
    this.referenceOrigin = null;
  }

  async runEvaluation() {
    if (this.running || !this.candidate.trim()) return;
    this.running = true;
    this.error = "";
    this.savedEvaluationId = null;
    this.report = null;
    this.pendingMetrics = [];
    // D2: a new run supersedes the snapshot view (the banner would be a lie).
    if (this.snapshotView) {
      this.snapshotView = null;
      toast.info("You are no longer viewing the snapshot.");
    }
    const body = $state.snapshot(this.request()) as EvaluationRequest;
    try {
      // E2: metrics appear as soon as each one is computed.
      const final = await streamEvaluation(body, (progress) => {
        this.report = progress.report;
        this.pendingMetrics = progress.pending;
      });
      if (final.error) {
        this.error = final.error;
        if (!final.report?.id) this.report = null;
      } else this.evaluatedKey = JSON.stringify(body);
    } catch (e) {
      this.error = (e as Error).message;
      this.report = null;
    } finally {
      this.running = false;
      this.pendingMetrics = [];
    }
  }

  async saveEvaluation(session: SessionInfo) {
    if (!this.report) return;
    if (!session.user) {
      authDialog.show("login", "Log in to save evaluations.");
      return;
    }
    if (!session.can_save) {
      toast.info(
        "Your account is waiting for authorization by an administrator.",
      );
      return;
    }
    this.saving = true;
    try {
      const saved = unwrap(
        await api.POST("/v1/evaluations", {
          body: {
            report: $state.snapshot(this.report) as EvaluationReport,
            generation_id: this.generationId,
          },
        }),
      );
      this.savedEvaluationId = saved.id;
      toast.success(
        this.generationName
          ? `Evaluation saved with “${this.generationName}”`
          : "Evaluation saved",
      );
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      this.saving = false;
    }
  }

  /**
   * Drops `savedEvaluationId` when the saved evaluation no longer exists (deleted on the Data
   * page, in another tab or session) — same guard as the Generate store's `validateSaved`:
   * only an explicit 404 clears it, so a transient error never re-enables Save by accident.
   */
  async validateSavedEvaluation() {
    const id = this.savedEvaluationId;
    if (!id || this.validatedSaved === id) return;
    this.validatedSaved = id;
    try {
      unwrap(
        await api.GET("/v1/evaluations/{evaluation_id}", {
          params: { path: { evaluation_id: id } },
        }),
      );
    } catch (e) {
      if (
        (e as { status?: number }).status === 404 &&
        this.savedEvaluationId === id
      ) {
        this.savedEvaluationId = null;
        toast.info("The saved evaluation no longer exists.");
      }
    }
  }

  /** The savedId `validateSavedEvaluation` already checked (avoids re-fetching per mount). */
  private validatedSaved: string | null = null;
}

let clientInstance: EvaluateState | null = null;

/**
 * One instance per context: a module-level singleton in the browser, so the
 * state survives client-side navigation (the reason this store exists), and a
 * fresh instance per SSR request — module state would otherwise be shared
 * across requests on the server. The SSR instance is never serialized: the
 * client creates its own and rehydrates from storage in `restore()`.
 */
export function getEvaluateState(): EvaluateState {
  if (browser) return (clientInstance ??= new EvaluateState());
  return new EvaluateState();
}
