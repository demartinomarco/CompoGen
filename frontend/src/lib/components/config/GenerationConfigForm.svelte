<script lang="ts">
  import { slide } from "svelte/transition";
  import * as Select from "$lib/components/ui/select/index.js";
  import * as ToggleGroup from "$lib/components/ui/toggle-group/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import { Slider } from "$lib/components/ui/slider/index.js";
  import { Input } from "$lib/components/ui/input/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Checkbox } from "$lib/components/ui/checkbox/index.js";
  import { Separator } from "$lib/components/ui/separator/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import { Button } from "$lib/components/ui/button/index.js";
  import ToggleRow from "./ToggleRow.svelte";
  import ModelInfoPopover from "./ModelInfoPopover.svelte";
  import DatasetChecklist from "./DatasetChecklist.svelte";
  import DatasetItemButton from "$lib/components/items/DatasetItemButton.svelte";
  import BrainIcon from "@lucide/svelte/icons/brain";
  import WrenchIcon from "@lucide/svelte/icons/wrench";
  import InfoIcon from "@lucide/svelte/icons/info";
  import XIcon from "@lucide/svelte/icons/x";
  import NetworkIcon from "@lucide/svelte/icons/network";
  import {
    agenticThinking,
    agenticMetricsMissingReference,
    coerceConfig,
    controlStates,
    FEW_SHOT_K_MAX_DEFAULT,
    defaultMaxTokens,
    findModel,
    generationModels,
    modelDisplayName,
    type GenerationConfig,
  } from "$lib/config/constraints";
  import type {
    Adjustment,
    CapabilitiesResponse,
    DatasetInfo,
    ExampleUsed,
    MetricsCatalog,
  } from "$lib/api/schema";

  /** Outcome of the last generation run, shown next to the example controls (G2). */
  export type RunInfo = {
    excludedItemIds: string[];
    examples: ExampleUsed[];
  };

  let {
    config = $bindable(),
    caps,
    datasets = [],
    metrics = null,
    runInfo = null,
    runInfoDismissed = false,
    onRunInfoDismiss,
    sourceDataset = null,
  }: {
    config: GenerationConfig;
    caps: CapabilitiesResponse | null;
    datasets?: DatasetInfo[];
    metrics?: MetricsCatalog | null;
    runInfo?: RunInfo | null;
    /** G18: the "From the last generation" card is dismissed. The flag lives
     * in the generate store (it survives panel toggles, which unmount this
     * form); the form only renders the card and reports the dismissal. */
    runInfoDismissed?: boolean;
    onRunInfoDismiss?: () => void;
    /** Dataset of the loaded source item, if any. Random few-shot draws from it
     * when no explicit filter is set, so the checklist renders it checked. */
    sourceDataset?: string | null;
  } = $props();

  let notes = $state<Adjustment[]>([]);
  // The adjustments alert can be closed; it returns when the set of
  // adjustments changes (a new signature means a new note worth showing).
  let notesDismissed = $state(false);
  let notesSig = $state("");

  /** Inline, dismissable note about the last GCD/CoT mutual-exclusion drop,
   * rendered under the two switches it concerns (Prompt section). */
  let conflictNote = $state<string | null>(null);

  const states = $derived(controlStates(config, caps));
  const model = $derived(
    findModel(caps, config.model.host, config.model.model),
  );
  const models = $derived(generationModels(caps));
  const groups = $derived([...new Set(models.map((m) => m.group))]);
  const limits = $derived(caps?.limits);
  const p = $derived(config.prompting);
  /** Agent (MCP) tools and the metrics the agent may use, from GET /v1/capabilities (PLAN M4).
   * Extrinsic metrics compare only against the user's reference diagram (never dataset diagrams). */
  const agentTools = $derived(caps?.agent_tools ?? []);
  const agentMetrics = $derived(
    metrics
      ? metrics.metrics.filter((m) =>
          caps?.agent_metrics
            ? caps.agent_metrics.some((a) => a.id === m.id)
            : !m.needs_reference,
        )
      : [],
  );
  const hasAgentReference = $derived(!!config.agentic.reference_diagram);
  /** G20: the effective metric selection — the explicit list, or the default
   * suite without the reference-needing metrics (they are opt-in). */
  const selectedAgentMetrics = $derived(
    config.agentic.metrics ??
      agentMetrics
        .filter((m) => m.in_default_suite && !m.needs_reference)
        .map((m) => m.id),
  );
  /** G20: the reference textarea appears only while the selection includes at
   * least one metric that needs it. Hiding is non-destructive: the text stays
   * in `agentic.reference_diagram` and reappears when one is re-enabled. */
  const agentReferenceWanted = $derived(
    selectedAgentMetrics.some((id) =>
      agentMetrics.some((m) => m.id === id && m.needs_reference),
    ),
  );
  /** The condition validateConfig turns into the agentic_metric_needs_reference
   * violation (Generate blocked): the effective selection includes a metric
   * that needs a reference while none is set. Stated by the amber note under
   * the list and the disabled Generate button's tooltip — deliberately not
   * by the red list under the spec textarea. */
  const metricsMissingReference = $derived(
    agenticMetricsMissingReference(config, caps, metrics),
  );
  const thinking = $derived(agenticThinking(config, model));

  /** G4: switching agentic mode on turns few-shot, RAG, CoT and GCD off
   * (agentic_excludes_prompting / gcd_not_with_agentic); switching it off
   * again restores what the user had on before — GCD included. The stash is
   * $state because the Examples section reads it: suspended rows stay
   * mounted only while they were visible before the suspension. */
  let stashedPrompting = $state<{
    fewShot: boolean;
    rag: boolean;
    cot: boolean;
    gcd: boolean;
  } | null>(null);

  function setAgentic(enabled: boolean) {
    if (enabled)
      stashedPrompting = {
        fewShot: p.few_shot.enabled,
        rag: p.rag.enabled,
        cot: p.cot.enabled,
        gcd: p.gcd ?? false,
      };
    const restore = enabled ? null : stashedPrompting;
    update((d) => {
      d.agentic.enabled = enabled;
      if (restore) {
        d.prompting.few_shot.enabled = restore.fewShot;
        d.prompting.rag.enabled = restore.rag;
        d.prompting.cot.enabled = restore.cot;
        d.prompting.gcd = restore.gcd;
      }
    });
    if (!enabled) stashedPrompting = null;
  }

  /** The slider's value: the example count, or 0 when few-shot is off. A stored
   * "none"-mode config (few-shot off with a leftover k) reads as 0, so the
   * slider and the no-examples state always agree. */
  const kValue = $derived(p.few_shot.enabled ? p.few_shot.k : 0);

  /** Slider bounds: 0 (no examples) up to the tighter of the two backend
   * ceilings. The UI only ever writes few_shot.k; rag.k stays in the config
   * as an inert field. */
  const kMin = $derived(limits?.few_shot_k_min ?? 0);
  const kMax = $derived(
    Math.min(
      limits?.few_shot_k_max ?? FEW_SHOT_K_MAX_DEFAULT,
      limits?.rag_k_max ?? 5,
    ),
  );

  /** G4: a valid agentic mode replaces the prompting techniques — the whole section is
   * disabled, with the rule's reason. */
  const examplesDisabled = $derived(states.few_shot);
  /** While agentic runs, the Examples section stays mounted but dimmed: the
   * controls are suspended, not gone (the stash brings them back with their
   * values), and keeping the shape stops the section above the agentic
   * switch from collapsing and dragging that switch upward. */
  const agenticOn = $derived(config.agentic.enabled);

  /** Retrieval is in effect: on now, or suspended-but-was-on. The coerced-off
   * config alone would let the suspended rows read a different state than the
   * one the user left behind, so while agentic runs the stash decides. */
  const ragActive = $derived(
    p.rag.enabled || (agenticOn && !!stashedPrompting?.rag),
  );

  /** The checklist's effective value. With random draws `null` means "the source item's
   * own dataset" (all datasets for a free-text specification), so render that dataset
   * checked instead of all — the boxes then say what the backend actually draws from.
   * The derived list only reaches the config once the user edits. The random reading
   * keys off ragActive, not the live flags: during agentic suspension few-shot reads
   * as off, and the raw `null` would re-check datasets the user deselected. */
  const dsValue = $derived(
    !ragActive && p.few_shot.datasets == null && sourceDataset
      ? [sourceDataset]
      : p.few_shot.datasets,
  );

  /** The slider: 0 turns examples off entirely (few-shot and RAG), any other
   * value turns few-shot on with that count. */
  function setK(v: number) {
    update((d) => {
      d.prompting.few_shot.k = v;
      d.prompting.few_shot.enabled = v > 0;
      // Zero examples means none: RAG has nothing to retrieve, and a stored
      // RAG-on/few-shot-off config would migrate back on (with rag.k).
      if (v === 0) d.prompting.rag.enabled = false;
    });
  }

  /** The RAG enable control (segment or switch). Activating it from zero
   * examples picks the smallest useful count, so RAG never runs with k = 0. */
  function setRag(enabled: boolean) {
    update((d) => {
      d.prompting.rag.enabled = enabled;
      if (enabled && kValue === 0) {
        d.prompting.few_shot.k = 1;
        d.prompting.few_shot.enabled = true;
      }
    });
  }

  /** GCD and CoT are mutually exclusive, but that conflict is soft: the
   * switch stays live and the one just enabled wins — enabling GCD turns
   * CoT off here, enabling CoT coerces GCD off (with a note) via
   * coerceConfig. Only the hard rules (no GCD on this model, agentic mode)
   * really disable the switch. */
  const gcdState = $derived(
    states.gcd.rule === "gcd_not_with_cot" ? { disabled: false } : states.gcd,
  );

  function setGcd(enabled: boolean) {
    if (enabled && p.cot.enabled)
      conflictNote =
        "Chain of thought is off: it cannot be combined with grammar-constrained decoding.";
    update((d) => {
      d.prompting.gcd = enabled;
      if (enabled) d.prompting.cot.enabled = false;
    });
  }

  /** Applies a change, then the constraint coercions; reports what was adjusted. */
  function update(mutate: (draft: GenerationConfig) => void) {
    const draft = structuredClone($state.snapshot(config)) as GenerationConfig;
    const previousDefault = defaultMaxTokens(draft, caps);
    mutate(draft);
    // G12: the max-tokens prefill follows the default cap (model, CoT, agent thinking) while it
    // still holds the previous default or is unset; values the user typed are kept (coerceConfig
    // clamps them to the context).
    const followsDefault =
      draft.decoding.max_tokens == null ||
      draft.decoding.max_tokens === previousDefault;
    if (followsDefault) draft.decoding.max_tokens = null;
    const result = coerceConfig(draft, caps);
    if (followsDefault)
      result.config.decoding.max_tokens = defaultMaxTokens(result.config, caps);
    config = result.config;
    // Adjustments that would pile into the top alert are either surfaced
    // inline where they happen (GCD/CoT) or already communicated by the
    // controls themselves: the agentic suspension dims the Examples section
    // in place and the expansion under the switch states the rule, so the
    // alert would only add distance and push the clicked switch downward.
    notes = result.adjustments.filter(
      (a) =>
        a.rule !== "few_shot_selection_follows_rag" &&
        a.rule !== "gcd_not_with_cot" &&
        a.rule !== "agentic_excludes_prompting" &&
        a.rule !== "gcd_not_with_agentic",
    );
    const sig = notes.map((n) => `${n.rule}:${n.message}`).join("\n");
    if (sig !== notesSig) {
      notesSig = sig;
      notesDismissed = false;
    }
    if (result.adjustments.some((a) => a.rule === "gcd_not_with_cot"))
      conflictNote =
        "Grammar-constrained decoding is off: it cannot be combined with chain of thought.";
  }

  function selectModel(value: string) {
    const [host, name] = value.split("::");
    const m = findModel(caps, host, name);
    update((d) => {
      d.model = {
        host: (m?.model_host ?? host) as typeof d.model.host,
        model: name,
        location: m?.location ?? null,
      };
    });
  }

  function num(value: string): number | null {
    if (value.trim() === "") return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }
</script>

<div class="grid gap-4 text-sm">
  <section class="grid gap-2">
    <div class="flex items-center justify-between gap-2">
      <Label for="cfg-model">Model</Label>
      <ModelInfoPopover {model} />
    </div>
    <Select.Root
      type="single"
      value="{config.model.host}::{config.model.model}"
      onValueChange={selectModel}
    >
      <Select.Trigger id="cfg-model" class="w-full">
        <span class="truncate"
          >{model
            ? modelDisplayName(model)
            : config.model.model || "Select a model"}</span
        >
      </Select.Trigger>
      <Select.Content>
        <!-- C10: glyph legend inside the list, sticky at its top: on touch
             devices there is no hover (a tap selects the row), and outside the
             list it would read as the selected model's capabilities. -->
        <div
          class="bg-popover sticky top-0 z-10 flex items-center gap-3 border-b px-2 py-1 text-xs text-muted-foreground"
        >
          <span class="flex items-center gap-1">
            <BrainIcon class="size-4" /> thinking
          </span>
          <span class="flex items-center gap-1">
            <WrenchIcon class="size-4" /> tools
          </span>
        </div>
        {#each groups as group (group)}
          <Select.Group>
            <Select.GroupHeading class="capitalize">{group}</Select.GroupHeading
            >
            {#each models.filter((m) => m.group === group) as m (m.model_host + m.model)}
              <Select.Item
                value="{m.model_host}::{m.model}"
                label={modelDisplayName(m)}
                disabled={!m.available}
              >
                <!-- C10: compact row — full name on hover (title), compact
                     capability icons (brain = thinking, wrench = tools).
                     C24: the row shows the admin's display name when set; the
                     tooltip always carries the canonical catalog name.
                     Offline rows are dimmed by the item wrapper (disabled)
                     and get a dot; "capabilities not verified" is catalog
                     metadata for most entries, so it lives on the detail
                     line under the trigger, not on every row. -->
                <span class="flex w-full items-center justify-between gap-2">
                  <span class="min-w-0 truncate" title={m.name}
                    >{modelDisplayName(m)}</span
                  >
                  {#if !m.available}
                    <span
                      class="size-1.5 shrink-0 rounded-full bg-muted-foreground/60"
                      aria-hidden="true"
                    ></span>
                  {:else}
                    <span
                      class="flex shrink-0 items-center gap-1 text-muted-foreground"
                    >
                      {#if m.supports_thinking}
                        <span title="Supports thinking">
                          <BrainIcon class="size-4" />
                        </span>
                      {/if}
                      {#if m.supports_tools}
                        <span title="Supports tools">
                          <WrenchIcon class="size-4" />
                        </span>
                      {/if}
                    </span>
                  {/if}
                </span>
              </Select.Item>
            {/each}
          </Select.Group>
        {/each}
      </Select.Content>
    </Select.Root>
  </section>

  {#if notes.length && !notesDismissed}
    <Alert.Root class="py-2">
      <Alert.Title class="text-xs">Adjusted automatically</Alert.Title>
      <Alert.Description class="text-xs">
        <ul class="list-disc pl-4">
          {#each notes as note, i (i)}<li>{note.message}</li>{/each}
        </ul>
      </Alert.Description>
      <Alert.Action>
        <Button
          variant="ghost"
          size="icon"
          class="text-muted-foreground hover:text-foreground size-6"
          aria-label="Dismiss the adjustments note"
          onclick={() => (notesDismissed = true)}
        >
          <XIcon class="size-3.5" />
        </Button>
      </Alert.Action>
    </Alert.Root>
  {/if}

  <Separator />
  <section class="grid gap-1">
    <h3
      class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
    >
      Prompt
    </h3>
    <div class="flex items-center justify-between gap-2 py-1">
      <Label for="cfg-format">Format</Label>
      <Select.Root
        type="single"
        value={p.format ?? "auto"}
        onValueChange={(v) =>
          update(
            (d) =>
              (d.prompting.format =
                v === "auto" ? null : (v as "chat" | "text")),
          )}
      >
        <Select.Trigger id="cfg-format" class="h-8 w-32" size="sm">
          {p.format ?? "auto"}
        </Select.Trigger>
        <Select.Content>
          <Select.Item value="auto" label="auto">auto</Select.Item>
          <Select.Item
            value="chat"
            label="chat"
            disabled={states["format.chat"].disabled}>chat</Select.Item
          >
          <Select.Item
            value="text"
            label="text"
            disabled={states["format.text"].disabled}>text</Select.Item
          >
        </Select.Content>
      </Select.Root>
    </div>
    <ToggleRow
      id="cfg-system"
      label="System prompt"
      hint="Use a system message (default: on when the model supports it)."
      checked={p.system_prompt ??
        (!states.system_prompt.disabled &&
          Boolean(model?.supports_system_prompt))}
      state={states.system_prompt}
      onchange={(v) => update((d) => (d.prompting.system_prompt = v))}
    />
    <ToggleRow
      id="cfg-grammar"
      label="Grammar prompting"
      hint="Include the PlantUML grammar in the prompt."
      checked={p.grammar_prompting ?? false}
      onchange={(v) => update((d) => (d.prompting.grammar_prompting = v))}
    />
    <ToggleRow
      id="cfg-gcd"
      label="Grammar-constrained decoding"
      checked={p.gcd ?? false}
      state={gcdState}
      onchange={setGcd}
    />
    <ToggleRow
      id="cfg-cot"
      label="Chain of thought"
      hint="Native thinking of the model."
      checked={p.cot.enabled}
      state={states.cot}
      onchange={(v) => update((d) => (d.prompting.cot.enabled = v))}
    />
    {#if conflictNote}
      <!-- Feedback for the GCD/CoT mutual exclusion lives under the two
           switches it concerns: the buttons stay where the user left them,
           only what follows the section moves, and the note closes. Amber
           like the dataset warning — a warning, not a blocking violation
           (destructive) and not helper text (muted). -->
      <div
        class="flex items-start justify-between gap-2 text-xs text-amber-700 dark:text-amber-400"
      >
        <span>{conflictNote}</span>
        <button
          type="button"
          class="opacity-70 hover:opacity-100"
          aria-label="Dismiss the mutual-exclusion note"
          onclick={() => (conflictNote = null)}
        >
          <XIcon class="size-4" />
        </button>
      </div>
    {/if}
  </section>

  <Separator />
  <section class="grid gap-1">
    <div class="flex items-center gap-1.5">
      <h3
        class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
      >
        Examples
      </h3>
      <!-- C9: the leak rule is a product constant; it lives in this tooltip and
           becomes concrete per run in the "From the last generation" card, so
           the section does not carry it as permanent prose. -->
      <Tooltip.Root>
        <Tooltip.Trigger>
          {#snippet child({ props })}
            <button
              {...props}
              type="button"
              class="text-muted-foreground/70 hover:text-foreground"
              aria-label="About Examples"
            >
              <InfoIcon class="size-4" />
            </button>
          {/snippet}
        </Tooltip.Trigger>
        <Tooltip.Content class="max-w-72">
          The loaded source item and its diagram variants are always excluded
          from examples and agent search.
        </Tooltip.Content>
      </Tooltip.Root>
    </div>
    {#if runInfo && !runInfoDismissed && (runInfo.examples.length || runInfo.excludedItemIds.length) && (p.few_shot.enabled || p.rag.enabled || config.agentic.enabled)}
      <!-- From the last run (G2): examples actually used and examples excluded by the leak filter.
           While agentic suspends the section the card dims and its item references go inert,
           like every other control here — the information stays, the interaction pauses. -->
      <div
        class="grid gap-1 rounded-md border bg-muted/40 px-2.5 py-2 text-xs {agenticOn
          ? 'opacity-50'
          : ''}"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="font-medium">From the last generation</span>
          {#if onRunInfoDismiss}
            <!-- G18: dismiss the card until the next run. Same compact ghost
                 dismiss as the adjustments note (C21 ladder: size-6 button,
                 14px glyph). -->
            <Button
              variant="ghost"
              size="icon"
              class="text-muted-foreground hover:text-foreground size-6"
              aria-label="Dismiss the last-generation card"
              onclick={onRunInfoDismiss}
            >
              <XIcon class="size-3.5" />
            </Button>
          {/if}
        </div>
        {#if runInfo.examples.length}
          {@const selectors = [
            ...new Set(runInfo.examples.map((e) => e.selector)),
          ]}
          <span class="flex flex-wrap items-baseline gap-x-1.5">
            <span class="text-muted-foreground">Examples used:</span>
            <!-- Provenance of the run: which mechanism chose them (the old Few-shot/RAG
                 toggles no longer say). One run uses one selector, so one chip. -->
            {#if selectors.length === 1}
              <span
                class="rounded border px-1 py-px font-mono text-[10px] tracking-wide text-muted-foreground uppercase"
                >{selectors[0]}</span
              >
            {/if}
            {#each runInfo.examples as e (e.item_id)}
              <DatasetItemButton
                itemId={e.item_id}
                diagramId={e.diagram_id}
                label={e.score != null
                  ? `${e.item_id} (${e.score})`
                  : e.item_id}
                disabled={agenticOn}
              />
            {/each}
          </span>
        {/if}
        {#if runInfo.excludedItemIds.length}
          <span class="flex flex-wrap items-baseline gap-x-1.5">
            <span class="text-muted-foreground">Excluded from examples:</span>
            {#each runInfo.excludedItemIds as id (id)}
              <DatasetItemButton itemId={id} disabled={agenticOn} />
            {/each}
          </span>
        {/if}
      </div>
    {/if}
    <!-- The slider owns "how many" (0 = none) and the RAG control owns "how"
         (random draws vs retrieval); Match appears only while RAG retrieves. -->
    <div class="grid gap-2 pt-1.5">
      <div class="grid gap-1.5">
        <div class="flex items-center justify-between text-xs">
          <span>Number of examples</span><span class="font-mono">{kValue}</span>
        </div>
        <Slider
          type="single"
          value={kValue}
          min={kMin}
          max={kMax}
          step={1}
          disabled={examplesDisabled.disabled}
          onValueChange={(v: number) => setK(v)}
          aria-label="Number of examples"
        />
        <p class="text-xs text-muted-foreground">
          {kValue === 0
            ? "No examples: the model sees only the specification."
            : p.rag.enabled
              ? "The k examples whose specification is most similar — word overlap (BM25) or embeddings."
              : "k examples sampled randomly — seeded and reproducible."}
        </p>
      </div>
      <!-- RAG is a switch row like Chain of thought: the slider above owns
           "how many", this owns "random draws vs retrieval". -->
      <ToggleRow
        id="cfg-rag"
        label="RAG"
        hint="Retrieve the k most similar examples instead of random ones."
        checked={p.rag.enabled}
        state={examplesDisabled}
        onchange={setRag}
      />
      {#if ragActive}
        <!-- The description line above already names lexical/semantic; a
           separate hint line would only restate it. While agentic suspends
           the section the row stays mounted (disabled) — but only when it
           was visible before, so toggling agentic never adds or removes
           rows in either starting state. -->
        <div transition:slide class="flex items-center justify-between gap-2">
          <span class="text-xs font-medium">Match</span>
          <!-- Fixed-width group with flex-1 segments: lexical and semantic
               read as one balanced pair, like the segmented rows elsewhere. -->
          <ToggleGroup.Root
            type="single"
            variant="outline"
            size="sm"
            class="w-36"
            value={p.rag.mode}
            onValueChange={(v) =>
              v &&
              update(
                (d) => (d.prompting.rag.mode = v as "lexical" | "semantic"),
              )}
            aria-label="Retrieval match"
          >
            <ToggleGroup.Item
              value="lexical"
              class="flex-1 text-muted-foreground data-[state=on]:text-foreground"
              disabled={examplesDisabled.disabled}>lexical</ToggleGroup.Item
            >
            <ToggleGroup.Item
              value="semantic"
              class="flex-1 text-muted-foreground data-[state=on]:text-foreground"
              disabled={examplesDisabled.disabled}>semantic</ToggleGroup.Item
            >
          </ToggleGroup.Root>
        </div>
      {/if}
      {#if (kValue > 0 || (agenticOn && stashedPrompting?.fewShot)) && datasets.length}
        <div transition:slide>
          <DatasetChecklist
            id="cfg-examples-ds"
            {datasets}
            value={dsValue}
            disabled={examplesDisabled.disabled}
            onchange={(v) =>
              update((d) => {
                // Random cannot express "all datasets" as null (null is the
                // item's own dataset there), so Select all writes the
                // explicit full list.
                d.prompting.few_shot.datasets =
                  v === null && !p.rag.enabled
                    ? datasets.map((x) => x.name)
                    : v;
              })}
          />
        </div>
      {/if}
    </div>
  </section>

  <Separator />
  <section class="grid gap-1">
    <h3
      class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
    >
      Agentic
    </h3>
    <ToggleRow
      id="cfg-agentic"
      label="Agentic mode"
      hint="The model can search and evaluate through tools before answering. Replaces few-shot, RAG and chain of thought."
      checked={config.agentic.enabled}
      state={states.agentic}
      onchange={setAgentic}
    />
    {#if config.agentic.enabled}
      <div transition:slide class="grid gap-2 pb-2 pl-1">
        <!-- G5: thinking is implicit in the agent loop (it alternates reasoning and tool
             calls); it is not the CoT switch, so it is shown here, not toggled. -->
        <div
          class="flex items-start gap-1.5 text-xs text-muted-foreground"
          data-testid="agent-thinking"
        >
          <BrainIcon class="size-4 shrink-0" />
          <span>
            {#if thinking}
              The agent thinks between tool calls (native thinking).
            {:else}
              No thinking: this model has no native thinking, the agent only
              calls tools.
            {/if}
            Few-shot, RAG, chain of thought and grammar-constrained decoding are off
            while the agent runs: it looks up examples itself with its search tools.
            Your previous settings return when you turn agentic off.
          </span>
        </div>
        <div class="flex items-center justify-between text-xs">
          <span>Max iterations</span><span class="font-mono"
            >{config.agentic.max_iterations}</span
          >
        </div>
        <Slider
          type="single"
          value={config.agentic.max_iterations}
          min={1}
          max={limits?.agentic_max_iterations_max ?? 16}
          step={1}
          onValueChange={(v: number) =>
            update((d) => (d.agentic.max_iterations = v))}
          aria-label="Max iterations"
        />
        <span class="text-xs font-medium">Tools</span>
        {#each agentTools as tool (tool.id)}
          <div class="flex items-center gap-2">
            <Checkbox
              id="cfg-tool-{tool.id}"
              checked={!config.agentic.tools ||
                config.agentic.tools.includes(tool.id)}
              onCheckedChange={(c) =>
                update((d) => {
                  const current =
                    d.agentic.tools ?? agentTools.map((t) => t.id);
                  const next = c
                    ? [...new Set([...current, tool.id])]
                    : current.filter((t) => t !== tool.id);
                  d.agentic.tools =
                    next.length === agentTools.length ? null : next;
                })}
            />
            <Label
              for="cfg-tool-{tool.id}"
              class="text-xs font-normal"
              title={tool.description}>{tool.label}</Label
            >
          </div>
        {/each}
        {#if metrics}
          <span class="mt-1 text-xs font-medium">Metrics the agent may use</span
          >
          {#if agentMetrics.some((m) => m.needs_reference)}
            <!-- Legend for the icon on the metrics below: its own muted row
                 above the checkboxes, so the metric names stay short. -->
            <span
              class="flex items-center gap-1.5 text-xs text-muted-foreground"
            >
              <NetworkIcon class="size-4 shrink-0" aria-hidden="true" />
              Needs a reference diagram
            </span>
          {/if}
          {#each agentMetrics as metric (metric.id)}
            <div class="flex items-center gap-2">
              <Checkbox
                id="cfg-agent-metric-{metric.id}"
                checked={selectedAgentMetrics.includes(metric.id)}
                onCheckedChange={(c) =>
                  update((d) => {
                    const current =
                      d.agentic.metrics ??
                      agentMetrics
                        .filter((m) => m.in_default_suite && !m.needs_reference)
                        .map((m) => m.id);
                    d.agentic.metrics = c
                      ? [...new Set([...current, metric.id])]
                      : current.filter((x) => x !== metric.id);
                  })}
              />
              <Label
                for="cfg-agent-metric-{metric.id}"
                class="flex flex-1 items-center gap-1 text-xs font-normal"
                title={metric.needs_reference && !hasAgentReference
                  ? "Available when you provide a reference diagram."
                  : undefined}
                >{metric.name}{#if metric.needs_reference}
                  <!-- Icon instead of the old "(needs reference)" prose; the
                       legend row above and the sr-only text carry the meaning.
                       ml-auto parks it at the row's right end, so the icons
                       form one scannable column instead of a ragged edge. -->
                  <NetworkIcon
                    class="ml-auto size-4 shrink-0 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <span class="sr-only">
                    (needs a reference diagram)</span
                  >{/if}</Label
              >
            </div>
          {/each}
          {#if agentReferenceWanted}
            <!-- G20: the field appears only in the context that gives it
                 meaning — a selected metric needs it — and sits after the
                 checkboxes, so the amber note below can still say "above".
                 Hiding is non-destructive: the text stays in the config and
                 reappears when a needing metric is re-enabled. -->
            <Label for="cfg-agent-reference" class="mt-1 text-xs font-medium"
              >Reference diagram</Label
            >
            <Textarea
              id="cfg-agent-reference"
              class="min-h-16 font-mono text-xs"
              maxlength={50000}
              placeholder="@startuml ... @enduml"
              value={config.agentic.reference_diagram ?? ""}
              oninput={(e: Event) => {
                const v = (e.currentTarget as HTMLTextAreaElement).value;
                update(
                  (d) => (d.agentic.reference_diagram = v.trim() ? v : null),
                );
              }}
            />
            <span class="text-xs text-muted-foreground"
              >Reference-based metrics compare only against this diagram, never
              against dataset diagrams.</span
            >
          {/if}
          {#if metricsMissingReference}
            <!-- The blocking counterpart of the icons: the backend would skip
                 these metrics (ignored_metrics in evaluate_diagram), so
                 Generate stays disabled — the fix is stated here, next to the
                 list it concerns, in the warning colour. -->
            <p class="text-xs text-amber-700 dark:text-amber-400">
              Some selected metrics need a reference diagram: add one above, or
              deselect them.
            </p>
          {/if}
        {/if}
      </div>
    {/if}
  </section>

  <Separator />
  <section class="grid gap-2">
    <h3
      class="text-xs font-semibold tracking-wider text-muted-foreground uppercase"
    >
      Decoding
    </h3>
    <div class="grid grid-cols-3 gap-2">
      <div class="grid gap-1">
        <Label for="cfg-temp" class="text-xs">Temperature</Label>
        <Input
          id="cfg-temp"
          type="number"
          step="0.1"
          min="0"
          max="2"
          placeholder="0"
          class="h-8"
          value={config.decoding.temperature ?? ""}
          onchange={(e) =>
            update(
              (d) => (d.decoding.temperature = num(e.currentTarget.value)),
            )}
        />
      </div>
      <div class="grid gap-1">
        <Label for="cfg-maxtok" class="text-xs">Max tokens</Label>
        <Input
          id="cfg-maxtok"
          type="number"
          min="1"
          max={model?.context_size ?? undefined}
          placeholder={model?.context_size
            ? `${Math.round(model.context_size / 1024)}k`
            : "e.g. 2048"}
          class="h-8"
          value={config.decoding.max_tokens ?? ""}
          onchange={(e) =>
            update((d) => (d.decoding.max_tokens = num(e.currentTarget.value)))}
        />
      </div>
      <div class="grid gap-1">
        <Label for="cfg-seed" class="text-xs">Seed</Label>
        <Input
          id="cfg-seed"
          type="number"
          class="h-8"
          value={config.decoding.seed ?? 0}
          onchange={(e) =>
            update((d) => (d.decoding.seed = num(e.currentTarget.value) ?? 0))}
        />
      </div>
    </div>
  </section>
</div>
