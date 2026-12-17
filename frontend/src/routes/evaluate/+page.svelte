<script lang="ts">
  import { onMount, tick } from "svelte";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Select from "$lib/components/ui/select/index.js";
  import * as DropdownMenu from "$lib/components/ui/dropdown-menu/index.js";
  import ConfigPanel from "$lib/components/config/ConfigPanel.svelte";
  import EvaluationConfigForm from "$lib/components/config/EvaluationConfigForm.svelte";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import MetricReport from "$lib/components/evaluation/MetricReport.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import DemoPicker from "$lib/components/items/DemoPicker.svelte";
  import ItemCombobox from "$lib/components/items/ItemCombobox.svelte";
  import { Separator } from "$lib/components/ui/separator/index.js";
  import { getEvaluateState } from "$lib/stores/evaluate.svelte";
  import { api, getItem, unwrap } from "$lib/api/client";
  import { stripQueryParams } from "$lib/url";
  import {
    takeEvaluateHandoff,
    takeEvaluationSnapshotHandoff,
  } from "$lib/stores/handoff";
  import { toast } from "svelte-sonner";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import EraserIcon from "@lucide/svelte/icons/eraser";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import PlayIcon from "@lucide/svelte/icons/play";
  import XIcon from "@lucide/svelte/icons/x";
  import SaveIcon from "@lucide/svelte/icons/save";
  import EllipsisIcon from "@lucide/svelte/icons/ellipsis";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";

  let { data } = $props();

  const evaluateState = getEvaluateState();

  /** Undo a save: delete the saved evaluation row (the workbench keeps the report);
   * the success toast is the confirmation — no popup for an undo. */
  async function unsaveEvaluation() {
    const id = evaluateState.savedEvaluationId;
    if (!id) return;
    try {
      const result = await api.DELETE("/v1/evaluations/{evaluation_id}", {
        params: { path: { evaluation_id: id } },
      });
      if (!result.response.ok) unwrap(result);
      evaluateState.savedEvaluationId = null;
      toast.success("Saved evaluation removed");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  onMount(() => {
    // Rehydrate the client state (sessionStorage snapshot) before anything
    // may write to storage or run.
    evaluateState.restore();
    // D2: a snapshot handoff (Data page "Open", admin review) reopens the saved
    // evaluation as a finished report — no auto-run, the report is already there.
    const snapshot = takeEvaluationSnapshotHandoff();
    if (snapshot) {
      void evaluateState.loadSnapshot(snapshot);
      return;
    }
    const handoff = takeEvaluateHandoff();
    if (!handoff) return;
    // Auto-run once the handoff — and its reference diagram — is settled (E1);
    // a direct visit to /evaluate stays manual. The flag guards against
    // running after the view unmounted mid-fetch.
    let cancelled = false;
    void (async () => {
      await evaluateState.applyHandoff(handoff);
      if (cancelled) return;
      await tick();
      if (cancelled || !evaluateState.candidate.trim()) {
        toast.info("Loaded the generated diagram");
        return;
      }
      toast.info("Evaluating…");
      evaluateState.runEvaluation();
    })();
    return () => (cancelled = true);
  });

  const request = $derived(evaluateState.request());
  // F3: a report still streaming from the current inputs is not stale —
  // evaluatedKey only catches up when the run finishes (evaluate.svelte.ts),
  // so comparing mid-stream would flash "inputs changed" on the first run.
  const stale = $derived(
    Boolean(evaluateState.report) &&
      !evaluateState.running &&
      JSON.stringify(request) !== evaluateState.evaluatedKey,
  );
  const isDefaultConfig = $derived(evaluateState.isDefaultConfig());

  // C16: the combobox shows "Custom" while the candidate diverges from the
  // loaded item's diagram (or no item backs it), like generate's spec flag.
  const comboboxCustom = $derived(
    evaluateState.candidate.trim().length > 0 &&
      (!evaluateState.sourceItem ||
        evaluateState.candidate !==
          (evaluateState.sourceItem.diagrams[0]?.content ?? "")),
  );

  /** F3: human label for a dataset diagram id — the base version ("base v0")
   * or the variant's tag ("shuffle_rename"); the underscored raw id is noise,
   * so it stays out of the selector (review). */
  function referenceOptionLabel(id: string): string {
    const m = /^v(\d+)_(.+)$/.exec(id);
    if (!m) return id;
    const [, version, tag] = m;
    return tag === "base" ? `base v${version}` : tag;
  }
  /** The id the reference still matches (null once it diverges: custom). */
  const referenceSourceId = $derived.by(() => {
    const origin = evaluateState.referenceOrigin;
    return origin && origin.content.trim() === evaluateState.reference.trim()
      ? origin.diagramId
      : null;
  });
  /** F3/review: the source selector only makes sense when the loaded dataset
   * item carries expert diagrams. The textarea placeholder follows the same
   * condition, so a custom specification (or no item at all) no longer gets
   * told to "pick an expert diagram of the source item" that isn't there.
   * Variants join the picker for single-base items (review): those items'
   * shuffle/rename variants are the only reference alternatives they have;
   * multi-base items keep their two base versions as the options. */
  const baseDiagrams = $derived(evaluateState.sourceItem?.diagrams ?? []);
  const variantDiagrams = $derived(
    baseDiagrams.length === 1 ? evaluateState.sourceVariants : [],
  );
  const sourceDiagrams = $derived([...baseDiagrams, ...variantDiagrams]);
  const hasSourceDiagrams = $derived(sourceDiagrams.length > 0);
  const referencePlaceholder = $derived(
    hasSourceDiagrams
      ? "Paste a reference diagram (PlantUML), or pick an expert diagram of the source item."
      : "Paste a reference diagram (PlantUML).",
  );
  /** The control strip (selector + remove) renders only while at least one of
   * the two controls has a reason to exist: a custom specification without a
   * reference would otherwise show a bare row holding just a disabled X. */
  const showReferenceControls = $derived(
    hasSourceDiagrams || evaluateState.hasReference(),
  );

  /** Manual combobox selection: the same flow as a random DemoPicker pick. */
  async function selectItem(itemId: string) {
    try {
      await evaluateState.pickDemo(await getItem(itemId));
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  /** C26: one-click escape back to a pristine page. Shared by the toolbar
   * button and the mobile overflow sheet (F6). */
  function clearAll() {
    evaluateState.clearAll();
    // The `?from=` marker on the data page describes a handoff that this
    // clear just discarded. The URL also returns to the pristine state.
    stripQueryParams("from");
  }

  // Persist the non-streaming state to sessionStorage (tab-close clears it).
  // Waits for `restored`: before rehydration the state is still the
  // pre-restore default, and writing it would clobber the saved snapshot.
  $effect(() => {
    if (!evaluateState.restored) return;
    evaluateState.snapshot();
  });

  // D2: the "viewing snapshot" banner dies as soon as an input or the config deviates.
  $effect(() => {
    if (!evaluateState.restored) return;
    evaluateState.syncSnapshotView();
  });

  // A savedEvaluationId whose evaluation was deleted elsewhere (another tab or the Data
  // page) would keep the button stuck on "Saved" and make feedback fail with 404: drop it.
  $effect(() => {
    if (
      evaluateState.restored &&
      evaluateState.savedEvaluationId &&
      !evaluateState.running
    )
      void evaluateState.validateSavedEvaluation();
  });
</script>

<svelte:head><title>Evaluate · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <div
      class="@container/toolbar flex flex-wrap items-center gap-2 border-b px-3 py-2 md:px-5 lg:min-h-12 lg:py-0"
    >
      <h1 class="mr-2 text-base font-semibold">Evaluate</h1>
      <div class="order-2 ml-auto flex items-center gap-2 lg:order-3">
        <!-- C26: one-click escape back to a pristine page. Left end of the
             action cluster, ahead of the Evaluate CTA. Disabled while a run
             is in flight: runEvaluation has no abort path (the generate
             toolbar's Clear all aborts first instead). The label follows the
             toolbar's width like the DemoPicker's (R2-b). -->
        <Button
          variant="ghost"
          aria-label="Clear all"
          class="max-sm:hidden"
          disabled={evaluateState.running}
          onclick={clearAll}
        >
          <EraserIcon class="size-4" />
          <span class="hidden @4xl/toolbar:inline">Clear all</span>
        </Button>
        <!-- E4: no "linked to …" badge — the handoff already tells the user where
             they came from, and the link itself is functional, not descriptive:
             generation_id rides the evaluation request (evaluate store) and ties a
             saved evaluation back to its generation. -->
        <Button
          size="sm"
          class="gap-1.5 max-sm:h-11"
          disabled={!evaluateState.candidate.trim() || evaluateState.running}
          onclick={() => evaluateState.runEvaluation()}
        >
          {#if evaluateState.running}<LoaderIcon
              class="size-4 animate-spin"
            />{:else}<PlayIcon class="size-4" />{/if}
          Evaluate
        </Button>
        <Button
          size="icon"
          variant={evaluateState.panelOpen ? "secondary" : "ghost"}
          class="size-8 max-sm:hidden"
          aria-label="Toggle configuration panel"
          aria-pressed={evaluateState.panelOpen}
          onclick={() => (evaluateState.panelOpen = !evaluateState.panelOpen)}
        >
          <SlidersIcon class="size-4" />
        </Button>
        <!-- F6: below sm the secondary actions leave the toolbar row for a
             labeled overflow sheet — a broom and a sliders icon say nothing
             on touch, and a destructive action must never be icon-only. -->
        <DropdownMenu.Root>
          <DropdownMenu.Trigger>
            {#snippet child({ props })}
              <Button
                {...props}
                size="icon"
                variant="ghost"
                class="size-11 sm:hidden"
                aria-label="More page actions"
              >
                <EllipsisIcon class="size-4" />
              </Button>
            {/snippet}
          </DropdownMenu.Trigger>
          <DropdownMenu.Content align="end" class="w-48">
            <DropdownMenu.Item
              class="text-destructive"
              disabled={evaluateState.running}
              onclick={clearAll}
            >
              <EraserIcon class="size-4" /> Clear all
            </DropdownMenu.Item>
            <DropdownMenu.Item
              onclick={() =>
                (evaluateState.panelOpen = !evaluateState.panelOpen)}
            >
              <SlidersIcon class="size-4" />
              {evaluateState.panelOpen
                ? "Hide evaluation settings"
                : "Evaluation settings"}
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Root>
      </div>
      <!-- C16: same toolbar layout as generate — the item-selection controls
           (DemoPicker + manual ItemCombobox) sit between title and actions at
           lg+, and drop to their own full-width row on narrow screens. -->
      <div class="order-3 basis-full lg:hidden" aria-hidden="true"></div>
      <div
        class="order-4 flex min-w-0 flex-1 items-center gap-2 lg:order-2 max-sm:flex-col max-sm:items-stretch"
      >
        <DemoPicker
          datasets={data.datasets}
          onpick={(item) => void evaluateState.pickDemo(item)}
          class="max-sm:w-full"
        />
        <div class="mx-1 flex h-6 items-center max-sm:hidden">
          <Separator orientation="vertical" />
        </div>
        <ItemCombobox
          datasets={data.datasets}
          selectedId={evaluateState.sourceItem?.item_id ?? null}
          custom={comboboxCustom}
          onselect={selectItem}
        />
      </div>
    </div>

    <!-- D2: snapshot view — the page shows a saved evaluation as a finished report.
         The banner dies on any input/config deviation or a new run (see the store). -->
    {#if evaluateState.snapshotView}
      <div
        class="flex items-center gap-2 border-b bg-muted/40 px-3 py-1.5 text-xs md:px-5"
        data-testid="snapshot-banner"
      >
        <span class="min-w-0 truncate"
          >Viewing snapshot: {evaluateState.snapshotView.label}</span
        >
        <Button
          size="sm"
          variant="ghost"
          class="ml-auto h-6 px-2 text-xs"
          onclick={() => evaluateState.exitSnapshot()}
        >
          Exit
        </Button>
      </div>
    {/if}

    {#if data.catalogErrors.length}
      <Alert.Root variant="destructive" class="m-3 w-auto">
        <Alert.Title>Backend not available</Alert.Title>
        <Alert.Description>{data.catalogErrors.join(" ")}</Alert.Description>
      </Alert.Root>
    {/if}

    <!-- F3/review: the Reference card's control strip. Declared at the page
         level (not inside the card) so it can be passed conditionally: a
         custom specification without a reference gets no strip at all
         instead of a bare row holding just the disabled X. -->
    {#snippet refControls()}
      {#if hasSourceDiagrams}
        <Label class="text-xs font-medium text-muted-foreground"
          >Reference source</Label
        >
        <Select.Root
          type="single"
          value={evaluateState.referenceOrigin?.diagramId ?? ""}
          onValueChange={(v) =>
            evaluateState.sourceItem &&
            evaluateState.setReferenceFromItem(evaluateState.sourceItem, v)}
        >
          <!-- No fixed width: with w-28 the base's justify-between
                 pinned the caret to the right edge and left a dead
                 gap after the short diagram id; w-fit hugs the
                 content instead. -->
          <Select.Trigger size="sm" class="h-8" aria-label="Reference source">
            {#if referenceSourceId}
              {referenceOptionLabel(referenceSourceId)}
            {:else}
              custom
            {/if}
          </Select.Trigger>
          <!-- min-w-0: the base's min-w-36 (144px) outgrows the
                 content-width trigger and leaves a dead column right
                 of the (anchor-pinned) option rows; hug the trigger.
                 anchorWidth={false} (C10's escape hatch): the list sizes
                 to its content, so a short trigger label ("base v0")
                 cannot truncate the variant rows. -->
          <Select.Content class="min-w-0" anchorWidth={false}>
            {#each sourceDiagrams as d (d.diagram_id)}
              <Select.Item
                value={d.diagram_id}
                label={referenceOptionLabel(d.diagram_id)}
              >
                {referenceOptionLabel(d.diagram_id)}
              </Select.Item>
            {/each}
          </Select.Content>
        </Select.Root>
      {/if}
      <Button
        size="icon"
        variant="ghost"
        class="ml-auto size-8"
        aria-label="Remove the reference"
        title="Remove the reference"
        disabled={!evaluateState.hasReference()}
        onclick={() => evaluateState.removeReference()}
      >
        <XIcon class="size-4" />
      </Button>
    {/snippet}

    <div
      class="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_minmax(0,1fr)] xl:grid-rows-[minmax(0,1fr)]"
    >
      <!-- 1. Specification -->
      <section
        class="flex min-h-[35dvh] flex-col border-b xl:border-r xl:border-b-0"
        aria-label="Specification"
      >
        <!-- C11: fixed header band where the panes sit side by side (xl+), so
             the specification and report content share their top edge. The
             Diagrams pane header arrives with C12. -->
        <div
          class="flex flex-wrap items-center gap-2 px-3 pt-3 md:px-5 xl:min-h-12 xl:flex-nowrap xl:pt-0"
        >
          <Label for="eval-spec" class="text-sm font-medium"
            >Specification</Label
          >
        </div>
        <div class="flex min-h-0 flex-1 flex-col p-3 md:px-5 xl:pt-0">
          <Textarea
            id="eval-spec"
            bind:value={evaluateState.specification}
            placeholder="Specification (needed by the intrinsic semantic metrics)."
            class="min-h-48 field-sizing-fixed flex-1 resize-none text-sm leading-relaxed"
          />
        </div>
      </section>

      <!-- 2. Diagram(s): splits horizontally into generated / reference.
           C12 (generate pattern): labels and controls live outside the cards. -->
      <section
        class="flex min-h-[70dvh] min-w-0 flex-col border-b xl:min-h-0 xl:border-r xl:border-b-0"
        aria-label="Diagrams"
      >
        <!-- C12: same fixed band as the other panes — title only. The
             reference card below is always present (collapsible, collapsed
             by default), so nothing jumps position between states. -->
        <div
          class="flex flex-wrap items-center gap-2 px-3 pt-3 md:px-5 xl:min-h-12 xl:flex-nowrap xl:pt-0"
        >
          <span class="text-sm font-medium">Diagrams</span>
        </div>
        <div
          class="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3 md:px-5 xl:pt-0"
        >
          <!-- R2-c: the cards share the pane height (flex-1 basis-0: the whole
               pane for one card, half each with a reference) and the image
               view scales the diagram to fit, as on Generate. Hugging the
               content left empty space below and the diagrams tiny. The card
               name lives in its header (next to the view tabs), so the card
               top edge lines up with the spec textarea. -->
          <div
            class="flex min-h-72 flex-1 basis-0 flex-col overflow-hidden rounded-lg border"
          >
            <DiagramViewer
              bind:source={evaluateState.candidate}
              editable
              bind:view={evaluateState.candidateView}
              title="Generated"
              placeholder="Paste the generated diagram here, load a dataset example, or send it from Generate (Open in Evaluate)."
            />
          </div>
          <!-- F3 (revised per review): no add buttons in either pane — the
               reference card is always here, collapsed by default with its
               chevron at the header's right; its source select and remove
               live in the card's header strip, next to what they control. -->
          <div
            class={evaluateState.showReference
              ? "flex min-h-72 flex-1 basis-0 flex-col overflow-hidden rounded-lg border"
              : "flex shrink-0 flex-col overflow-hidden rounded-lg border"}
          >
            <DiagramViewer
              bind:source={evaluateState.reference}
              editable
              bind:view={evaluateState.referenceView}
              title="Reference"
              placeholder={referencePlaceholder}
              collapsible
              collapsed={!evaluateState.showReference}
              onToggleCollapsed={(c) => (evaluateState.showReference = !c)}
              subheader={showReferenceControls ? refControls : undefined}
            />
          </div>
        </div>
      </section>

      <!-- 3. Report -->
      <section class="flex min-h-[40dvh] min-w-0 flex-col" aria-label="Report">
        <!-- F2 pattern (generate): one fixed 48px band, never wraps. The stale
             state moved into the report body as an actionable callout (F3). -->
        <div class="flex h-12 shrink-0 items-center gap-2 px-3 md:px-5">
          <span class="text-sm font-medium">Report</span>
          <div class="ml-auto flex gap-2">
            <FeedbackButton
              session={data.session}
              targetType="evaluation"
              targetId={evaluateState.savedEvaluationId}
              snapshot={evaluateState.report as Record<string, unknown> | null}
              disabled={!evaluateState.report || evaluateState.running}
            />
            <Button
              size="sm"
              variant="outline"
              class="gap-1.5"
              disabled={!evaluateState.report ||
                evaluateState.running ||
                evaluateState.saving}
              onclick={() =>
                evaluateState.savedEvaluationId
                  ? unsaveEvaluation()
                  : evaluateState.saveEvaluation(data.session)}
            >
              <SaveIcon class="size-4" />
              {evaluateState.savedEvaluationId ? "Saved" : "Save"}
            </Button>
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto p-3 md:px-5 xl:pt-0">
          {#if evaluateState.error}
            <Alert.Root variant="destructive" class="mb-3">
              <Alert.Title>Evaluation failed</Alert.Title>
              <Alert.Description>{evaluateState.error}</Alert.Description>
            </Alert.Root>
          {/if}
          {#if evaluateState.report}
            <!-- F3: a passive "inputs changed" chip let stale metrics read as
                 current; the callout states it and offers the fix, and the
                 cards dim behind it. -->
            {#if stale}
              <div
                class="mb-3 flex flex-wrap items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 dark:border-amber-800 dark:bg-amber-950"
                role="status"
              >
                <p
                  class="min-w-0 flex-1 text-xs text-amber-800 dark:text-amber-300"
                >
                  Inputs changed since this report. Re-run to update.
                </p>
                <Button
                  size="sm"
                  disabled={evaluateState.running}
                  onclick={() => evaluateState.runEvaluation()}
                >
                  Re-run evaluation
                </Button>
              </div>
            {/if}
            <!-- E2: the report fills in metric by metric while it streams. -->
            <MetricReport
              report={evaluateState.report}
              metrics={data.metrics}
              pending={evaluateState.pendingMetrics}
              inputsChanged={stale}
            />
          {:else if evaluateState.running}
            <div class="grid gap-3">
              <Skeleton class="h-24" /><Skeleton class="h-24" /><Skeleton
                class="h-40"
              />
            </div>
          {:else}
            <!-- F3 (revised per review): no add button here either — the
                 collapsible Reference card in the Diagrams pane is the
                 single home for the reference controls. -->
            <p class="text-sm text-muted-foreground">
              Paste or open a diagram and press Evaluate. Add a reference
              diagram to enable the extrinsic metrics (CodeBLEU, reference
              embedding, LLM judge with reference, graph similarity).
            </p>
          {/if}
        </div>
      </section>
    </div>
  </div>

  <ConfigPanel bind:open={evaluateState.panelOpen} title="Evaluation settings">
    <EvaluationConfigForm
      bind:config={evaluateState.config}
      caps={data.capabilities}
      metrics={data.metrics}
      hasReference={evaluateState.hasReference()}
      hasSpecification={evaluateState.specification.trim().length > 0}
    />
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultConfig}
        onclick={() => evaluateState.restoreDefaults()}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>
