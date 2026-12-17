<script lang="ts">
  import { onMount, untrack } from "svelte";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Switch } from "$lib/components/ui/switch/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import * as DropdownMenu from "$lib/components/ui/dropdown-menu/index.js";
  import * as Dialog from "$lib/components/ui/dialog/index.js";
  import ConfigPanel from "$lib/components/config/ConfigPanel.svelte";
  import GenerationConfigForm from "$lib/components/config/GenerationConfigForm.svelte";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import AgenticOutputView from "$lib/components/generation/AgenticOutputView.svelte";
  import SaveDialog from "$lib/components/generation/SaveDialog.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import DemoPicker from "$lib/components/items/DemoPicker.svelte";
  import ItemCombobox from "$lib/components/items/ItemCombobox.svelte";
  import ItemViewerDialog from "$lib/components/items/ItemViewerDialog.svelte";
  import { Separator } from "$lib/components/ui/separator/index.js";
  import { getGenerateState } from "$lib/stores/generate.svelte";
  import { takeGenerateSnapshotHandoff } from "$lib/stores/handoff";
  import { stripQueryParams } from "$lib/url";
  import { itemViewer } from "$lib/stores/item-viewer.svelte";
  import { api, getItem, unwrap } from "$lib/api/client";
  import { toast } from "svelte-sonner";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import EraserIcon from "@lucide/svelte/icons/eraser";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import SparklesIcon from "@lucide/svelte/icons/sparkles";
  import SquareIcon from "@lucide/svelte/icons/square";
  import SaveIcon from "@lucide/svelte/icons/save";
  import ScaleIcon from "@lucide/svelte/icons/scale";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import EllipsisIcon from "@lucide/svelte/icons/ellipsis";

  let { data } = $props();

  const generateState = getGenerateState();

  // One-shot: seeds caps + the canonical default config (pure, SSR-safe);
  // later mounts (tab switches) keep the live state from the store.
  untrack(() => generateState.init(data.capabilities, data.metrics));

  onMount(() => {
    // Rehydrate the client state (sessionStorage snapshot, saved config)
    // before anything may write to storage or run.
    generateState.restore();
    // D1: a snapshot handoff (Data page "Open", admin review) reopens the saved
    // generation as a finished result — after restore(), so the record's config
    // is coerced against the capabilities.
    const handoff = takeGenerateSnapshotHandoff();
    if (handoff) generateState.loadSnapshot(handoff);
  });

  // D1: the "viewing snapshot" banner dies as soon as the spec/config deviate.
  $effect(() => {
    if (!generateState.restored) return;
    generateState.syncSnapshotView();
  });

  const violations = $derived(generateState.violations());
  const canGenerate = $derived(generateState.canGenerate());
  /** Empty dataset selection: the disabled Generate button repeats the
   * checklist warning on hover — the red violation list sits below the
   * textarea, far from the button the user is staring at. */
  const examplesEmpty = $derived(
    violations.some((v) => v.rule === "few_shot_requires_dataset"),
  );
  /** Agent metrics that need a reference diagram are selected but none is
   * set: the violation message rides the disabled Generate button on hover
   * (like examplesEmpty) instead of a warning inside the config panel. */
  const missingReferenceMsg = $derived(
    violations.find((v) => v.rule === "agentic_metric_needs_reference")
      ?.message,
  );
  /** The red list under the spec textarea. The reference-metric guardrail is
   * kept out of it on purpose: the backend skips those metrics at runtime
   * instead of rejecting the request, and its reason already rides the
   * disabled Generate button and the amber note in the config panel — a
   * third, red, far-away copy would only add noise. */
  const visibleViolations = $derived(
    violations.filter((v) => v.rule !== "agentic_metric_needs_reference"),
  );
  const hasResult = $derived(generateState.hasResult());
  const hasLive = $derived(
    generateState.running &&
      Boolean(generateState.gen.live.thinking || generateState.gen.live.output),
  );

  /**
   * Feedback snapshot of the current result: only what the feedback refers to (config +
   * diagram). The full record carries trace, examples and rendered prompt — megabytes on
   * agentic runs — which would bloat the feedback request (the gateway snapshots saved
   * targets itself).
   */
  function feedbackSnapshot(): Record<string, unknown> | null {
    const record = generateState.gen.record;
    if (!record) return null;
    return {
      id: record.id,
      config: record.config,
      diagram: record.diagram,
      best_effort: record.best_effort,
    };
  }

  // A savedId from an earlier session whose generation was deleted elsewhere (another tab
  // or the Data page) would keep showing "Saved" and make feedback fail with 404: drop it.
  $effect(() => {
    if (
      generateState.restored &&
      generateState.savedId &&
      !generateState.running
    )
      void generateState.validateSaved();
  });
  /** Examples used / excluded by the last run, shown in the config panel (G2). */
  const runInfo = $derived({
    excludedItemIds: generateState.gen.excludedItemIds,
    examples: generateState.gen.examples,
  });
  const isDefaultConfig = $derived(generateState.isDefaultConfig());

  /** Dataset of the loaded source item (the request always carries its id, so the
   * backend uses it as the few-shot draw source); the config checklist renders it
   * checked when random mode has no explicit filter. */
  const sourceDataset = $derived.by(() => {
    const item = generateState.sourceItem;
    if (!item) return null;
    return (
      data.datasets.find((d) => d.items.some((i) => i.id === item.id))?.name ??
      null
    );
  });

  /**
   * The item combobox shows "Custom" when the spec has text but diverges
   * from the selected item: edited by hand, or the item was cleared (G1).
   */
  const comboboxCustom = $derived(
    generateState.specification.trim().length > 0 &&
      (generateState.specCustom || !generateState.sourceItem),
  );

  /** C26: one-click escape back to a pristine page. Shared by the toolbar
   * button and the mobile overflow sheet (F6). */
  // F13: Clear all is destructive and one click from the run controls; the
  // wipe goes through a confirm dialog instead of firing immediately.
  let clearConfirm = $state(false);

  function clearAll() {
    generateState.clearAll();
    // The data page's `?from=` marker describes a handoff the clear just
    // discarded; the URL returns to its pristine state too.
    stripQueryParams("from");
  }

  /** Undo a save: delete the saved row (the workbench keeps the result); the
   * success toast is the confirmation — no popup for an undo. */
  async function unsaveGeneration() {
    const id = generateState.savedId;
    if (!id) return;
    try {
      const result = await api.DELETE("/v1/generations/{generation_id}", {
        params: { path: { generation_id: id } },
      });
      if (!result.response.ok) unwrap(result);
      generateState.savedId = null;
      toast.success("Saved generation removed");
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  /** Manual combobox selection: the same flow as a random DemoPicker pick. */
  async function selectItem(itemId: string) {
    try {
      generateState.pickDemo(await getItem(itemId));
    } catch (e) {
      toast.error((e as Error).message);
    }
  }

  // Persist the config (localStorage) and the non-streaming state (sessionStorage).
  // Both wait for `restored`: before rehydration the state is still the
  // pre-restore default, and writing it would clobber the saved snapshot/config.
  $effect(() => {
    if (!generateState.restored) return;
    if (generateState.config) generateState.saveConfig();
  });
  $effect(() => {
    if (!generateState.restored) return;
    generateState.snapshot();
  });
</script>

<!-- G13: live text of the running model call (`delta` events); flex-col-reverse keeps the view
     pinned to the newest text. -->
{#snippet liveText(cls: string)}
  <div
    class="flex flex-col-reverse overflow-y-auto text-xs {cls}"
    data-testid="live-output"
    aria-live="polite"
  >
    <div class="grid gap-2">
      {#if generateState.gen.live.thinking}
        <p class="whitespace-pre-wrap text-muted-foreground italic">
          {generateState.gen.live.thinking}
        </p>
      {/if}
      {#if generateState.gen.live.output}
        <pre class="font-mono whitespace-pre-wrap">{generateState.gen.live
            .output}</pre>
      {/if}
    </div>
  </div>
{/snippet}

<svelte:head><title>Generate · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <!-- Toolbar -->
    <div
      class="@container/toolbar flex flex-wrap items-center gap-2 border-b px-3 py-2 md:px-5 lg:min-h-12 lg:py-0"
    >
      <h1 class="mr-2 text-base font-semibold">Generate</h1>
      <div class="order-2 ml-auto flex items-center gap-2 lg:order-3">
        <!-- F13: Clear all leaves the run cluster — a divider separates it
             from the run controls, its label stays visible on desktop, and
             the wipe goes through a confirm dialog, not one click. -->
        <Button
          variant="ghost"
          class="gap-1 max-sm:hidden"
          onclick={() => (clearConfirm = true)}
        >
          <EraserIcon class="size-4" /> Clear all
        </Button>
        <div class="mx-0.5 flex h-6 items-center max-sm:hidden">
          <Separator orientation="vertical" />
        </div>
        <!-- F13: the run cluster — Auto run modifies running, so it sits
             beside the CTA instead of floating between Clear all and
             Generate; the divider and the proximity do the grouping (no box:
             a card around the cluster reads as cards-in-cards against the
             toolbar's own border). -->
        <div class="flex items-center gap-2">
          <div class="flex items-center gap-1.5">
            <Switch
              id="auto-generate"
              bind:checked={generateState.autoGenerate}
              size="sm"
            />
            <Tooltip.Root>
              <Tooltip.Trigger>
                {#snippet child({ props })}
                  <Label {...props} for="auto-generate" class="text-xs"
                    >Auto run</Label
                  >
                {/snippet}
              </Tooltip.Trigger>
              <Tooltip.Content
                >Auto run: starts the generation ≈2.5 s after you stop typing
                (needs at least 40 characters).</Tooltip.Content
              >
            </Tooltip.Root>
          </div>
          {#if generateState.running}
            <Button
              variant="secondary"
              class="max-sm:h-11"
              onclick={() => generateState.stop()}
            >
              <SquareIcon class="size-4" /> Stop
            </Button>
          {:else}
            <!-- G15: while the auto-run debounce counts down the Generate
                 button carries Overleaf-style diagonal stripes sweeping across
                 it (keyframes in layout.css); the moment the run fires the
                 button switches to Stop and the stripes end.
                 The tooltip trigger sits on a span wrapper: a disabled button
                 swallows pointer events, so it could never carry the trigger
                 itself; the wrapper receives them and passes them through. -->
            <Tooltip.Root>
              <Tooltip.Trigger>
                {#snippet child({ props })}
                  <span {...props} class="inline-flex">
                    <Button
                      disabled={!canGenerate}
                      class={`max-sm:h-11 ${
                        generateState.autoPending && canGenerate
                          ? "bg-[repeating-linear-gradient(45deg,rgb(255_255_255/0.18)_0_10px,transparent_10px_20px)] animate-[auto-stripes_0.9s_linear_infinite] motion-reduce:animate-none"
                          : ""
                      }`}
                      onclick={() => generateState.generate()}
                    >
                      <SparklesIcon class="size-4" /> Generate
                    </Button>
                  </span>
                {/snippet}
              </Tooltip.Trigger>
              {#if examplesEmpty}
                <Tooltip.Content>
                  At least one dataset must stay selected.
                </Tooltip.Content>
              {:else if missingReferenceMsg}
                <Tooltip.Content>{missingReferenceMsg}</Tooltip.Content>
              {/if}
            </Tooltip.Root>
          {/if}
        </div>
        <div class="mx-0.5 flex h-6 items-center max-sm:hidden">
          <Separator orientation="vertical" />
        </div>
        <Button
          size="icon"
          variant={generateState.panelOpen ? "secondary" : "ghost"}
          class="size-8 max-sm:hidden"
          aria-label="Toggle configuration panel"
          aria-pressed={generateState.panelOpen}
          onclick={() => (generateState.panelOpen = !generateState.panelOpen)}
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
              onclick={() => (clearConfirm = true)}
            >
              <EraserIcon class="size-4" /> Clear all
            </DropdownMenu.Item>
            <DropdownMenu.Item
              onclick={() =>
                (generateState.panelOpen = !generateState.panelOpen)}
            >
              <SlidersIcon class="size-4" />
              {generateState.panelOpen
                ? "Hide generation settings"
                : "Generation settings"}
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Root>
      </div>
      <!-- Narrow screens: the item-selection controls move to their own
           full-width row below title and actions (order-4 after the break).
           F6: below sm that row stacks — example picker on one full-width
           line, item combobox beneath — so neither truncates. -->
      <div class="order-3 basis-full lg:hidden" aria-hidden="true"></div>
      <div
        class="order-4 flex min-w-0 flex-1 items-center gap-2 lg:order-2 max-sm:flex-col max-sm:items-stretch"
      >
        <!-- F13: the two loading concepts stay distinct: the example picker
             (dataset scope + shuffle) as one unit, and the exact-item
             combobox behind the separator, introduced by its own field. -->
        <DemoPicker
          datasets={data.datasets}
          onpick={(item) => generateState.pickDemo(item)}
          class="max-sm:w-full"
        />
        <div class="mx-1 flex h-6 items-center max-sm:hidden">
          <Separator orientation="vertical" />
        </div>
        <ItemCombobox
          datasets={data.datasets}
          selectedId={generateState.sourceItem?.id ?? null}
          custom={comboboxCustom}
          onselect={selectItem}
        />
      </div>
    </div>

    <!-- D1: snapshot view — the page shows a saved generation as a finished result.
         The banner dies on any spec/config deviation or a new run (see the store). -->
    {#if generateState.snapshotView}
      <div
        class="flex items-center gap-2 border-b bg-muted/40 px-3 py-1.5 text-xs md:px-5"
        data-testid="snapshot-banner"
      >
        <span class="min-w-0 truncate"
          >Viewing snapshot: {generateState.snapshotView.label}</span
        >
        <Button
          size="sm"
          variant="ghost"
          class="ml-auto h-6 px-2 text-xs"
          onclick={() => generateState.exitSnapshot()}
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

    <!-- Two panes: specification | output. C17: at lg+ the column is pinned
         to the viewport (see +layout.svelte), so the grid row is fixed and
         the panes lose their dvh floors — the settings panel next to them
         can no longer stretch the row past the screen. -->
    <div
      class="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-2 lg:grid-rows-[minmax(0,1fr)]"
    >
      <section
        class="flex min-h-[40dvh] flex-col border-b lg:min-h-0 lg:border-r lg:border-b-0"
        aria-label="Specification"
      >
        <!-- F2 (audit 2026-12-16): one fixed 48px band per pane (C11's intent,
             now enforced): both headers share a baseline and their content
             starts on the same y. The band never wraps — the old flex-wrap
             let the Output action rail stack into a second row. -->
        <div class="flex h-12 shrink-0 items-center gap-2 px-3 md:px-5">
          <Label for="spec" class="shrink-0 text-sm font-medium"
            >Specification</Label
          >
          <span class="ml-auto min-w-0 truncate text-xs text-muted-foreground"
            >{generateState.specification.length} chars</span
          >
        </div>
        <!-- lg:pt-0: the fixed band centers the title with 14px of air below
             it; extra content padding would double the gap under the title. -->
        <div
          class="flex min-h-0 flex-1 flex-col overflow-y-auto p-3 md:px-5 lg:pt-0"
        >
          <Textarea
            id="spec"
            bind:value={generateState.specification}
            oninput={() => {
              generateState.specCustom = true;
              generateState.scheduleAuto();
            }}
            placeholder="Describe the software system to design (free text), or load a random example from a dataset."
            class="min-h-64 flex-1 resize-none text-sm leading-relaxed field-sizing-fixed"
          />
          {#if visibleViolations.length}
            <ul class="mt-2 grid gap-1 text-xs text-destructive" role="alert">
              {#each visibleViolations as v, i (i)}<li>{v.message}</li>{/each}
            </ul>
          {/if}
          <!-- G16: the run-summary line ("model · few-shot · GCD …") used to
               sit here. It duplicated the settings panel and raised the
               textarea's bottom edge with no Output-pane counterpart (the
               bottom half of C11's asymmetry). The violations list above is
               the only thing that belongs under the field. -->
        </div>
      </section>

      <!-- @container: the run actions collapse into a labeled … menu when the
           pane (not the viewport) is too narrow for the fixed 48px header
           band (F2). -->
      <section
        class="@container flex min-h-[60dvh] min-w-0 flex-col lg:min-h-0"
        aria-label="Output"
      >
        <!-- F2 (audit 2026-12-16): the same fixed 48px band as Specification —
             title + status left (min-w-0, shrinking, never wrapping), actions
             right. Below @xl (pane < 576px, e.g. with the settings panel
             open) Open and Save move into the … menu with labels; the thumbs
             keep their aria-labels and tooltip. -->
        <div class="flex h-12 shrink-0 items-center gap-2 px-3 md:px-5">
          <div class="flex min-w-0 items-center gap-2">
            <span class="shrink-0 text-sm font-medium">Output</span>
            <Badge
              variant={generateState.gen.error ? "destructive" : "outline"}
              class="shrink-0 gap-1"
            >
              {#if generateState.running}
                <LoaderIcon class="size-3 animate-spin" />{/if}
              {generateState.gen.status}
            </Badge>
            <!-- G15: the auto-generation debounce is observable before it
                 fires — a muted countdown chip (tabular-nums: the digits do
                 not jitter the row) instead of silence. -->
            {#if generateState.autoPending}
              <span class="shrink-0 text-xs text-muted-foreground tabular-nums">
                runs in {generateState.autoIn}s
              </span>
            {/if}
            {#if generateState.gen.tokenUsage?.total_tokens}
              <span class="min-w-0 truncate text-xs text-muted-foreground">
                {generateState.gen.tokenUsage.total_tokens} tokens
                {#if generateState.gen.record?.timings?.total_ms}· {(
                    generateState.gen.record.timings.total_ms / 1000
                  ).toFixed(1)} s{/if}
              </span>
            {/if}
          </div>
          <div class="ml-auto flex shrink-0 items-center gap-2">
            <!-- Demo flow (M4): the expert diagram goes to the human evaluation, never to the agent. -->
            <!-- F4: the title rides on a wrapper span — the button base sets
                 disabled:pointer-events-none, so a title on the disabled
                 button itself can never fire; the span still gets the hover. -->
            <span
              class="hidden @xl:inline-flex"
              title={generateState.sourceItem
                ? `Uses the expert diagram of ${generateState.sourceItem.title} as reference when available`
                : "Open in Evaluate"}
            >
              <Button
                size="sm"
                variant="outline"
                class="gap-1.5"
                disabled={!hasResult || generateState.running}
                onclick={() => generateState.openInEvaluate()}
              >
                <ScaleIcon class="size-4" />
                Open in Evaluate
              </Button>
            </span>
            <FeedbackButton
              session={data.session}
              targetType="generation"
              targetId={generateState.savedId}
              snapshot={feedbackSnapshot()}
              disabled={generateState.running}
            />
            <span
              class="hidden @xl:inline-flex"
              title={generateState.savedId
                ? "Saved: click to remove the saved row"
                : hasResult
                  ? "Save"
                  : "Nothing to save yet: the run produced no diagram"}
            >
              <Button
                size="sm"
                variant="outline"
                class="gap-1.5"
                disabled={!hasResult || generateState.running}
                onclick={() =>
                  generateState.savedId
                    ? unsaveGeneration()
                    : generateState.requestSave(data.session)}
              >
                <SaveIcon class="size-4" />
                {generateState.savedId ? "Saved" : "Save"}
              </Button>
            </span>
            <DropdownMenu.Root>
              <DropdownMenu.Trigger>
                {#snippet child({ props })}
                  <Button
                    {...props}
                    size="icon"
                    variant="outline"
                    class="size-7 @xl:hidden"
                    aria-label="More generation actions"
                  >
                    <EllipsisIcon class="size-4" />
                  </Button>
                {/snippet}
              </DropdownMenu.Trigger>
              <DropdownMenu.Content align="end" class="w-48">
                <DropdownMenu.Item
                  disabled={!hasResult || generateState.running}
                  onclick={() => generateState.openInEvaluate()}
                >
                  <ScaleIcon class="size-4" /> Open in Evaluate
                </DropdownMenu.Item>
                <DropdownMenu.Item
                  disabled={!hasResult || generateState.running}
                  onclick={() =>
                    generateState.savedId
                      ? unsaveGeneration()
                      : generateState.requestSave(data.session)}
                >
                  <SaveIcon class="size-4" />
                  {generateState.savedId ? "Saved" : "Save"}
                </DropdownMenu.Item>
              </DropdownMenu.Content>
            </DropdownMenu.Root>
          </div>
        </div>

        <!-- C17: the pane scrolls inside itself when pinned, like the
             evaluate diagram stack — steps + diagram card never inflate it. -->
        <div
          class="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3 md:px-5 lg:pt-0"
        >
          {#if generateState.gen.error}
            <Alert.Root variant="destructive">
              <Alert.Title>Generation failed</Alert.Title>
              <Alert.Description>{generateState.gen.error}</Alert.Description>
            </Alert.Root>
          {/if}
          {#if generateState.gen.adjustments.length}
            <div
              class="grid gap-1 rounded-md border bg-muted/40 px-3 py-2 text-xs"
            >
              {#each generateState.gen.adjustments as a, i (i)}
                <span>⚙ {a.message}</span>
              {/each}
            </div>
          {/if}

          <!-- Review (post-F2): the steps trace stays above the card where it
               was; the card's top edge meets the spec textarea whenever no
               steps row is present (non-agentic runs). -->
          {#if generateState.gen.steps.length || generateState.running}
            <div class="grid gap-2">
              <button
                type="button"
                class="flex items-center gap-1 text-left text-xs font-semibold tracking-wider text-muted-foreground uppercase"
                aria-expanded={generateState.showSteps}
                onclick={() =>
                  (generateState.showSteps = !generateState.showSteps)}
              >
                <ChevronDownIcon
                  class="size-4 transition-transform {generateState.showSteps
                    ? ''
                    : '-rotate-90'}"
                />
                Steps ({generateState.gen.steps.length})
              </button>
              {#if generateState.showSteps}
                <div class="max-h-[40dvh] overflow-y-auto pr-1">
                  <AgenticOutputView
                    steps={generateState.gen.steps}
                    isGenerating={generateState.running}
                    outputRule={generateState.gen.outputRule}
                    metrics={data.metrics}
                    runId={generateState.runId}
                  />
                </div>
              {/if}
            </div>
          {/if}
          <div class="min-h-80 flex-1 overflow-hidden rounded-lg border">
            {#if hasResult}
              <DiagramViewer
                source={generateState.gen.diagram}
                bind:view={generateState.diagramView}
              />
            {:else if hasLive}
              <!-- G13: what the model is writing, as it writes it — fills the
                   card for any run, agentic or not. -->
              <div class="h-full min-h-80">
                {@render liveText("h-full min-h-80 p-3")}
              </div>
            {:else}
              <!-- F4: the empty state names the next action instead of telling
                   the user to press a button that stays disabled until the
                   spec is valid; while disabled, the first violation (the same
                   text the button tooltip carries) states the reason here. -->
              <div
                class="flex h-full min-h-80 flex-col items-center justify-center gap-3 p-6 text-center"
              >
                {#if generateState.running}
                  <p class="text-sm text-muted-foreground">Generating…</p>
                {:else}
                  <p class="max-w-md text-sm text-muted-foreground">
                    {canGenerate
                      ? "The diagram appears here once you generate."
                      : (visibleViolations[0]?.message ??
                        "Write a specification to enable Generate.")}
                  </p>
                  <p class="text-xs text-muted-foreground">
                    {canGenerate
                      ? "with Auto run on, generation starts ~2.5 s after you stop typing"
                      : "or load a random example from the toolbar"}
                  </p>
                {/if}
              </div>
            {/if}
          </div>
        </div>
      </section>
    </div>
  </div>

  <ConfigPanel bind:open={generateState.panelOpen} title="Generation settings">
    {#if generateState.config}
      <GenerationConfigForm
        bind:config={generateState.config}
        caps={data.capabilities}
        datasets={data.datasets}
        metrics={data.metrics}
        {runInfo}
        runInfoDismissed={generateState.runInfoDismissed}
        onRunInfoDismiss={() => (generateState.runInfoDismissed = true)}
        {sourceDataset}
      />
    {/if}
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultConfig}
        onclick={() => generateState.restoreDefaults()}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>

<!-- F13: the destructive one-click wipe now interrupts: confirm, then clear. -->
<Dialog.Root
  open={clearConfirm}
  onOpenChange={(o) => !o && (clearConfirm = false)}
>
  <Dialog.Content class="sm:max-w-sm">
    <Dialog.Header>
      <Dialog.Title>Clear the workbench?</Dialog.Title>
      <Dialog.Description>
        Removes the specification, the settings and the output. This cannot be
        undone.
      </Dialog.Description>
    </Dialog.Header>
    <div class="flex justify-end gap-2">
      <Button variant="outline" size="sm" onclick={() => (clearConfirm = false)}
        >Cancel</Button
      >
      <Button
        variant="destructive"
        size="sm"
        onclick={() => {
          clearConfirm = false;
          clearAll();
        }}>Clear all</Button
      >
    </div>
  </Dialog.Content>
</Dialog.Root>

<SaveDialog
  bind:open={generateState.saveOpen}
  record={generateState.gen.record}
  onsaved={(s) => (generateState.savedId = s.id)}
/>

<!-- G11: one viewer instance for every dataset reference on this page. -->
<ItemViewerDialog
  bind:open={itemViewer.open}
  bind:selected={itemViewer.selected}
  title={itemViewer.item?.title ?? "Loading…"}
  subtitle={itemViewer.item?.item_id}
  specification={itemViewer.item?.specification ?? ""}
  diagrams={(itemViewer.item?.diagrams ?? []).map((d) => ({
    id: d.diagram_id,
    label: d.diagram_id,
    content: d.content,
  }))}
  loading={itemViewer.loading}
  error={itemViewer.error}
/>
