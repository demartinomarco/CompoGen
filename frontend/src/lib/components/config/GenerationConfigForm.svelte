<script lang="ts">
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
  import ToggleRow from "./ToggleRow.svelte";
  import DatasetChecklist from "./DatasetChecklist.svelte";
  import DatasetItemButton from "$lib/components/items/DatasetItemButton.svelte";
  import BrainIcon from "@lucide/svelte/icons/brain";
  import WrenchIcon from "@lucide/svelte/icons/wrench";
  import InfoIcon from "@lucide/svelte/icons/info";
  import {
    agenticThinking,
    coerceConfig,
    controlStates,
    FEW_SHOT_K_MAX_DEFAULT,
    defaultMaxTokens,
    findModel,
    generationModels,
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
    sourceDataset = null,
  }: {
    config: GenerationConfig;
    caps: CapabilitiesResponse | null;
    datasets?: DatasetInfo[];
    metrics?: MetricsCatalog | null;
    runInfo?: RunInfo | null;
    /** Dataset of the loaded source item, if any. Random few-shot draws from it
     * when no explicit filter is set, so the checklist renders it checked. */
    sourceDataset?: string | null;
  } = $props();

  let notes = $state<Adjustment[]>([]);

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
  const thinking = $derived(agenticThinking(config, model));

  /** G4: switching agentic mode on turns few-shot, RAG and CoT off (agentic_excludes_prompting);
   * switching it off again restores what the user had on before. */
  let stashedPrompting: {
    fewShot: boolean;
    rag: boolean;
    cot: boolean;
  } | null = null;

  function setAgentic(enabled: boolean) {
    if (enabled)
      stashedPrompting = {
        fewShot: p.few_shot.enabled,
        rag: p.rag.enabled,
        cot: p.cot.enabled,
      };
    const restore = enabled ? null : stashedPrompting;
    update((d) => {
      d.agentic.enabled = enabled;
      if (restore) {
        d.prompting.few_shot.enabled = restore.fewShot;
        d.prompting.rag.enabled = restore.rag;
        d.prompting.cot.enabled = restore.cot;
      }
    });
    if (!enabled) stashedPrompting = null;
  }

  /** The Examples section asks one question — "how are examples chosen?" — whose answer is
   * derived from the config: RAG on = similar (retrieval), few-shot on without RAG = random,
   * neither = none. coerceConfig migrates stored RAG-alone configs (few-shot off, RAG on) to
   * similar, so few-shot is on whenever RAG is. */
  const exampleMode = $derived<"none" | "random" | "similar">(
    p.rag.enabled ? "similar" : p.few_shot.enabled ? "random" : "none",
  );

  /** Unified k bounds: at least 1 (k = 0 is the "none" mode, not a slider position), at most
   * the tighter of the two backend ceilings. The UI only ever writes few_shot.k; rag.k stays
   * in the config as an inert field. */
  const kMin = $derived(Math.max(1, limits?.few_shot_k_min ?? 0));
  const kMax = $derived(
    Math.min(
      limits?.few_shot_k_max ?? FEW_SHOT_K_MAX_DEFAULT,
      limits?.rag_k_max ?? 5,
    ),
  );

  /** G4: a valid agentic mode replaces the prompting techniques — the whole section is
   * disabled, with the rule's reason. */
  const examplesDisabled = $derived(states.few_shot);

  /** The checklist's effective value. In random mode `null` means "the source item's
   * own dataset" (all datasets for a free-text specification), so render that dataset
   * checked instead of all — the boxes then say what the backend actually draws from.
   * The derived list only reaches the config once the user edits. */
  const dsValue = $derived(
    exampleMode === "random" && p.few_shot.datasets == null && sourceDataset
      ? [sourceDataset]
      : p.few_shot.datasets,
  );

  function setExampleMode(mode: "none" | "random" | "similar") {
    if (mode === exampleMode) return;
    update((d) => {
      const fs = d.prompting.few_shot;
      fs.enabled = mode !== "none";
      d.prompting.rag.enabled = mode === "similar";
      // Entering an example mode with k = 0 would coerce few-shot off
      // (few_shot_k_zero); "none" is the explicit zero-example state, so start at 1.
      if (fs.enabled && fs.k === 0) fs.k = 1;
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
    notes = result.adjustments.filter(
      (a) => a.rule !== "few_shot_selection_follows_rag",
    );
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
    <Label for="cfg-model">Model</Label>
    <Select.Root
      type="single"
      value="{config.model.host}::{config.model.model}"
      onValueChange={selectModel}
    >
      <Select.Trigger id="cfg-model" class="w-full">
        <span class="truncate"
          >{model?.name ?? (config.model.model || "Select a model")}</span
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
            <BrainIcon class="size-3.5" /> thinking
          </span>
          <span class="flex items-center gap-1">
            <WrenchIcon class="size-3.5" /> tools
          </span>
        </div>
        {#each groups as group (group)}
          <Select.Group>
            <Select.GroupHeading class="capitalize">{group}</Select.GroupHeading
            >
            {#each models.filter((m) => m.group === group) as m (m.model_host + m.model)}
              <Select.Item
                value="{m.model_host}::{m.model}"
                label={m.name}
                disabled={!m.available}
              >
                <!-- C10: compact row — full name on hover (title), compact
                     capability icons (brain = thinking, wrench = tools).
                     Offline rows are dimmed by the item wrapper (disabled)
                     and get a dot; "capabilities not verified" is catalog
                     metadata for most entries, so it lives on the detail
                     line under the trigger, not on every row. -->
                <span class="flex w-full items-center justify-between gap-2">
                  <span class="min-w-0 truncate" title={m.name}>{m.name}</span>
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
                          <BrainIcon class="size-3.5" />
                        </span>
                      {/if}
                      {#if m.supports_tools}
                        <span title="Supports tools">
                          <WrenchIcon class="size-3.5" />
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
    {#if model}
      <p class="text-xs text-muted-foreground">
        {model.model_host} · {model.location}
        {#if model.context_size}
          · {Math.round(model.context_size / 1024)}k context{/if}
        {#if model.unverified}
          · capabilities not verified{/if}
      </p>
      {#if model.notes}<p class="text-xs text-muted-foreground">
          {model.notes}
        </p>{/if}
    {/if}
  </section>

  {#if notes.length}
    <Alert.Root class="py-2">
      <Alert.Title class="text-xs">Adjusted automatically</Alert.Title>
      <Alert.Description class="text-xs">
        <ul class="list-disc pl-4">
          {#each notes as note, i (i)}<li>{note.message}</li>{/each}
        </ul>
      </Alert.Description>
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
      state={states.gcd}
      onchange={(v) => update((d) => (d.prompting.gcd = v))}
    />
    <ToggleRow
      id="cfg-cot"
      label="Chain of thought"
      hint="Native thinking of the model."
      checked={p.cot.enabled}
      state={states.cot}
      onchange={(v) => update((d) => (d.prompting.cot.enabled = v))}
    />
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
              <InfoIcon class="size-3.5" />
            </button>
          {/snippet}
        </Tooltip.Trigger>
        <Tooltip.Content class="max-w-72">
          The loaded source item and its diagram variants are always excluded
          from examples and agent search.
        </Tooltip.Content>
      </Tooltip.Root>
    </div>
    {#if runInfo && (runInfo.examples.length || runInfo.excludedItemIds.length) && (p.few_shot.enabled || p.rag.enabled || config.agentic.enabled)}
      <!-- From the last run (G2): examples actually used and examples excluded by the leak filter. -->
      <div class="grid gap-1 rounded-md border bg-muted/40 px-2.5 py-2 text-xs">
        <span class="font-medium">From the last generation</span>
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
              />
            {/each}
          </span>
        {/if}
        {#if runInfo.excludedItemIds.length}
          <span class="flex flex-wrap items-baseline gap-x-1.5">
            <span class="text-muted-foreground">Excluded from examples:</span>
            {#each runInfo.excludedItemIds as id (id)}
              <DatasetItemButton itemId={id} />
            {/each}
          </span>
        {/if}
      </div>
    {/if}
    <!-- One question — "how are examples chosen?" — replaces the old Few-shot and RAG
         toggles: the choice is the enable. None/random/similar map 1:1 onto the backend
         states; stored RAG-alone configs are migrated to similar by coerceConfig. -->
    <div class="grid gap-2 pt-1.5">
      <div class="grid gap-1.5">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-1.5">
            <span class="text-xs font-medium">How examples are chosen</span>
            {#if examplesDisabled.disabled && examplesDisabled.reason}
              <Tooltip.Root>
                <Tooltip.Trigger>
                  {#snippet child({ props })}
                    <button
                      {...props}
                      type="button"
                      class="text-muted-foreground hover:text-foreground"
                      aria-label="Why are the example controls disabled?"
                    >
                      <InfoIcon class="size-3.5" />
                    </button>
                  {/snippet}
                </Tooltip.Trigger>
                <Tooltip.Content class="max-w-64"
                  >{examplesDisabled.reason}</Tooltip.Content
                >
              </Tooltip.Root>
              <span id="cfg-examples-reason" class="sr-only"
                >{examplesDisabled.reason}</span
              >
            {/if}
          </div>
          <!-- The technique's name as the docs and the records carry it, so the UI
               vocabulary maps onto the backend's (few_shot / RAG selector). -->
          {#if exampleMode !== "none"}
            <span
              class="rounded border px-1 py-px font-mono text-[10px] tracking-wide text-muted-foreground uppercase"
              title={exampleMode === "random"
                ? "Few-shot prompting: k examples sampled randomly."
                : "Retrieval-augmented generation: the k most similar examples are retrieved."}
              >{exampleMode === "random" ? "few-shot" : "rag"}</span
            >
          {/if}
        </div>
        <ToggleGroup.Root
          type="single"
          variant="outline"
          size="sm"
          class="w-full"
          value={exampleMode}
          onValueChange={(v) =>
            v && setExampleMode(v as "none" | "random" | "similar")}
          aria-label="How examples are chosen"
          aria-describedby={examplesDisabled.disabled
            ? "cfg-examples-reason"
            : undefined}
        >
          <!-- Selected takes the bench's active-state language (Olive Ash wash +
               full-ink type, as the navbar's current page); Instrument Green stays
               for actions, so it does not mark a selection. -->
          <ToggleGroup.Item
            value="none"
            class="flex-1 text-muted-foreground data-[state=on]:text-foreground"
            disabled={examplesDisabled.disabled}>None</ToggleGroup.Item
          >
          <ToggleGroup.Item
            value="random"
            class="flex-1 text-muted-foreground data-[state=on]:text-foreground"
            disabled={examplesDisabled.disabled}>Random</ToggleGroup.Item
          >
          <ToggleGroup.Item
            value="similar"
            class="flex-1 text-muted-foreground data-[state=on]:text-foreground"
            disabled={examplesDisabled.disabled}>Similar</ToggleGroup.Item
          >
        </ToggleGroup.Root>
        <p class="text-xs text-muted-foreground">
          {exampleMode === "none"
            ? "No examples: the model sees only the specification."
            : exampleMode === "random"
              ? "k examples sampled randomly — seeded and reproducible."
              : "The k examples whose specification is most similar — word overlap (BM25) or embeddings."}
        </p>
      </div>
      {#if exampleMode !== "none"}
        <!-- Tight groups (label + control), separated disclosure blocks; flush with
             the segmented control above (no indent zigzag). -->
        <div class="grid gap-3 pb-1">
          <div class="grid gap-1.5">
            <div class="flex items-center justify-between text-xs">
              <span>Number of examples</span><span class="font-mono"
                >{p.few_shot.k}</span
              >
            </div>
            <Slider
              type="single"
              value={p.few_shot.k}
              min={kMin}
              max={kMax}
              step={1}
              disabled={examplesDisabled.disabled}
              onValueChange={(v: number) =>
                update((d) => (d.prompting.few_shot.k = v))}
              aria-label="Number of examples"
            />
          </div>
          {#if exampleMode === "similar"}
            <!-- The description line above already names lexical/semantic; a
               separate hint line would only restate it. -->
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium">Match</span>
              <ToggleGroup.Root
                type="single"
                variant="outline"
                size="sm"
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
                  class="text-muted-foreground data-[state=on]:text-foreground"
                  disabled={examplesDisabled.disabled}>lexical</ToggleGroup.Item
                >
                <ToggleGroup.Item
                  value="semantic"
                  class="text-muted-foreground data-[state=on]:text-foreground"
                  disabled={examplesDisabled.disabled}
                  >semantic</ToggleGroup.Item
                >
              </ToggleGroup.Root>
            </div>
          {/if}
          {#if datasets.length}
            <DatasetChecklist
              id="cfg-examples-ds"
              {datasets}
              value={dsValue}
              disabled={examplesDisabled.disabled}
              onchange={(v) =>
                update((d) => {
                  // Random cannot express "all datasets" as null (null is the item's
                  // own dataset there), so Select all writes the explicit full list.
                  d.prompting.few_shot.datasets =
                    v === null && exampleMode === "random"
                      ? datasets.map((x) => x.name)
                      : v;
                })}
            />
          {/if}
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
      <div class="grid gap-2 pb-2 pl-1">
        <!-- G5: thinking is implicit in the agent loop (it alternates reasoning and tool
             calls); it is not the CoT switch, so it is shown here, not toggled. -->
        <div
          class="flex items-start gap-1.5 text-xs text-muted-foreground"
          data-testid="agent-thinking"
        >
          <BrainIcon class="mt-0.5 size-3.5 shrink-0" />
          <span>
            {#if thinking}
              The agent thinks between tool calls (native thinking).
            {:else}
              No thinking: this model has no native thinking, the agent only
              calls tools.
            {/if}
            Few-shot, RAG and chain of thought are off: the agent looks up examples
            itself with its search tools.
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
        <Label for="cfg-agent-reference" class="mt-1 text-xs font-medium"
          >Reference diagram (for the agent, optional)</Label
        >
        <Textarea
          id="cfg-agent-reference"
          class="min-h-16 font-mono text-xs"
          maxlength={50000}
          placeholder="@startuml ... @enduml"
          value={config.agentic.reference_diagram ?? ""}
          oninput={(e: Event) => {
            const v = (e.currentTarget as HTMLTextAreaElement).value;
            update((d) => (d.agentic.reference_diagram = v.trim() ? v : null));
          }}
        />
        <span class="text-xs text-muted-foreground"
          >Reference-based metrics compare only against this diagram, never
          against dataset diagrams.</span
        >
        {#if metrics}
          <span class="mt-1 text-xs font-medium">Metrics the agent may use</span
          >
          {#each agentMetrics as metric (metric.id)}
            <div class="flex items-center gap-2">
              <Checkbox
                id="cfg-agent-metric-{metric.id}"
                checked={config.agentic.metrics
                  ? config.agentic.metrics.includes(metric.id)
                  : metric.in_default_suite}
                onCheckedChange={(c) =>
                  update((d) => {
                    const current =
                      d.agentic.metrics ??
                      agentMetrics
                        .filter((m) => m.in_default_suite)
                        .map((m) => m.id);
                    d.agentic.metrics = c
                      ? [...new Set([...current, metric.id])]
                      : current.filter((x) => x !== metric.id);
                  })}
              />
              <Label
                for="cfg-agent-metric-{metric.id}"
                class="text-xs font-normal"
                title={metric.needs_reference && !hasAgentReference
                  ? "Available when you provide a reference diagram."
                  : undefined}
                >{metric.name}{#if metric.needs_reference}<span
                    class="text-muted-foreground"
                  >
                    (needs reference)</span
                  >{/if}</Label
              >
            </div>
          {/each}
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
