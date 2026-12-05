<script lang="ts">
  import { onDestroy, onMount, untrack } from "svelte";
  import { goto } from "$app/navigation";
  import { Button } from "$lib/components/ui/button/index.js";
  import { Textarea } from "$lib/components/ui/textarea/index.js";
  import { Switch } from "$lib/components/ui/switch/index.js";
  import { Label } from "$lib/components/ui/label/index.js";
  import { Badge } from "$lib/components/ui/badge/index.js";
  import * as Alert from "$lib/components/ui/alert/index.js";
  import * as Tooltip from "$lib/components/ui/tooltip/index.js";
  import ConfigPanel from "$lib/components/config/ConfigPanel.svelte";
  import GenerationConfigForm from "$lib/components/config/GenerationConfigForm.svelte";
  import DiagramViewer from "$lib/components/diagram/DiagramViewer.svelte";
  import AgenticOutputView from "$lib/components/generation/AgenticOutputView.svelte";
  import SaveDialog from "$lib/components/generation/SaveDialog.svelte";
  import FeedbackButton from "$lib/components/feedback/FeedbackButton.svelte";
  import DemoPicker from "$lib/components/items/DemoPicker.svelte";
  import SourceItemBadge from "$lib/components/items/SourceItemBadge.svelte";
  import {
    coerceConfig,
    defaultGenerationConfig,
    findModel,
    normalizeConfig,
    validateConfig,
    type GenerationConfig,
  } from "$lib/config/constraints";
  import {
    createGenerationState,
    streamGeneration,
    type GenerationState,
  } from "$lib/generation/stream";
  import { setEvaluateHandoff } from "$lib/stores/handoff";
  import { deepEqual } from "$lib/utils";
  import { authDialog } from "$lib/stores/auth-dialog.svelte";
  import type { ItemDetail } from "$lib/api/schema";
  import SlidersIcon from "@lucide/svelte/icons/sliders-horizontal";
  import RotateCcwIcon from "@lucide/svelte/icons/rotate-ccw";
  import SparklesIcon from "@lucide/svelte/icons/sparkles";
  import SquareIcon from "@lucide/svelte/icons/square";
  import SaveIcon from "@lucide/svelte/icons/save";
  import ScaleIcon from "@lucide/svelte/icons/scale";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import ChevronDownIcon from "@lucide/svelte/icons/chevron-down";
  import { toast } from "svelte-sonner";

  let { data } = $props();

  // Bumped when the defaults change, so browsers pick up the new defaults once.
  const CONFIG_KEY = "compogen.generate.config.v2";
  const AUTO_DELAY_MS = 2500;
  const AUTO_MIN_LENGTH = 40;

  let specification = $state("");
  let sourceItem = $state<{ id: string; title: string } | null>(null);
  let config = $state<GenerationConfig>(
    untrack(() => defaultGenerationConfig(data.capabilities)),
  );
  let panelOpen = $state(false);
  let autoGenerate = $state(true);
  let gen = $state<GenerationState>(createGenerationState());
  let running = $state(false);
  let showSteps = $state(true);
  let saveOpen = $state(false);
  let savedId = $state<string | null>(null);
  let diagramView = $state<"code" | "image" | "graph">("image");

  let controller: AbortController | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let lastRequestKey = "";

  const violations = $derived(validateConfig(config, data.capabilities));
  const model = $derived(
    findModel(data.capabilities, config.model.host, config.model.model),
  );
  const canGenerate = $derived(
    specification.trim().length > 0 && violations.length === 0,
  );
  const hasResult = $derived(Boolean(gen.diagram));
  /** Examples used / excluded by the last run, shown in the config panel (G2). */
  const runInfo = $derived({
    excludedItemIds: gen.excludedItemIds,
    examples: gen.examples,
  });
  /** Canonical defaults, coerced like a saved config — reset target and comparison baseline (C3). */
  const defaultConfig = $derived(
    coerceConfig(defaultGenerationConfig(data.capabilities), data.capabilities)
      .config,
  );
  const isDefaultConfig = $derived(deepEqual(config, defaultConfig));

  function restoreDefaults() {
    // Fresh copy: the config form may mutate the bound config in place.
    config = structuredClone(defaultConfig);
  }

  onMount(() => {
    try {
      const saved = localStorage.getItem(CONFIG_KEY);
      if (saved) {
        config = coerceConfig(
          normalizeConfig(JSON.parse(saved), data.capabilities),
          data.capabilities,
        ).config;
        if (
          !findModel(data.capabilities, config.model.host, config.model.model)
        ) {
          config = defaultGenerationConfig(data.capabilities);
        }
      }
    } catch {
      /* ignore a corrupt saved config */
    }
  });

  $effect(() => {
    const snapshot = JSON.stringify(config);
    try {
      localStorage.setItem(CONFIG_KEY, snapshot);
    } catch {
      /* storage unavailable */
    }
  });

  onDestroy(() => {
    controller?.abort();
    if (timer) clearTimeout(timer);
  });

  function requestBody() {
    return {
      specification: specification.trim(),
      source_item_id: sourceItem?.id ?? null,
      exclude_item_ids: [],
      ...$state.snapshot(config),
    };
  }

  async function generate() {
    if (timer) clearTimeout(timer);
    if (!canGenerate) return;
    controller?.abort();
    const current = new AbortController();
    controller = current;
    const body = requestBody();
    lastRequestKey = JSON.stringify(body);
    running = true;
    savedId = null;
    try {
      await streamGeneration(
        body,
        (state) => {
          if (controller === current) gen = state;
        },
        current.signal,
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError" && controller === current) {
        gen = {
          ...gen,
          error: (e as Error).message,
          status: "Generation failed",
          done: true,
        };
      }
    } finally {
      if (controller === current) {
        running = false;
        controller = null;
      }
    }
  }

  function stop() {
    controller?.abort();
    controller = null;
    running = false;
    gen = { ...gen, status: "Stopped", done: true };
  }

  /** Debounced auto-generation: fires once the user stops typing; aborts the in-flight request. */
  function scheduleAuto() {
    if (timer) clearTimeout(timer);
    if (!autoGenerate) return;
    timer = setTimeout(() => {
      if (specification.trim().length < AUTO_MIN_LENGTH) return;
      if (JSON.stringify(requestBody()) === lastRequestKey) return;
      void generate();
    }, AUTO_DELAY_MS);
  }

  function pickDemo(item: ItemDetail) {
    specification = item.specification;
    sourceItem = { id: item.item_id, title: item.title };
    toast.info(`Loaded ${item.title}`);
    if (autoGenerate) void generate();
  }

  function openInEvaluate() {
    setEvaluateHandoff({
      specification: specification.trim(),
      candidate: gen.diagram,
      sourceItemId: sourceItem?.id ?? null,
      generationId: savedId,
    });
    void goto("/evaluate?from=generate");
  }

  function requestSave() {
    if (!data.session.user) {
      authDialog.show("login", "Log in to save generations.");
      return;
    }
    if (!data.session.can_save) {
      toast.info(
        "Your account is waiting for authorization by an administrator.",
      );
      return;
    }
    saveOpen = true;
  }
</script>

<svelte:head><title>Generate · CompoGen</title></svelte:head>

<div class="flex min-h-0 flex-1">
  <div class="flex min-w-0 flex-1 flex-col">
    <!-- Toolbar -->
    <div class="flex flex-wrap items-center gap-2 border-b px-3 py-2 md:px-5">
      <h1 class="mr-2 text-base font-semibold">Generate</h1>
      <DemoPicker datasets={data.datasets} onpick={pickDemo} />
      <div class="ml-auto flex items-center gap-2">
        <div class="flex items-center gap-1.5">
          <Switch id="auto-generate" bind:checked={autoGenerate} size="sm" />
          <Tooltip.Root>
            <Tooltip.Trigger>
              {#snippet child({ props })}
                <Label {...props} for="auto-generate" class="text-xs"
                  >Auto</Label
                >
              {/snippet}
            </Tooltip.Trigger>
            <Tooltip.Content
              >Generate automatically when you stop typing.</Tooltip.Content
            >
          </Tooltip.Root>
        </div>
        {#if running}
          <Button size="sm" variant="secondary" class="gap-1.5" onclick={stop}>
            <SquareIcon class="size-4" /> Stop
          </Button>
        {:else}
          <Button
            size="sm"
            class="gap-1.5"
            disabled={!canGenerate}
            onclick={generate}
          >
            <SparklesIcon class="size-4" /> Generate
          </Button>
        {/if}
        <Button
          size="icon"
          variant={panelOpen ? "secondary" : "ghost"}
          class="size-8"
          aria-label="Toggle configuration panel"
          aria-pressed={panelOpen}
          onclick={() => (panelOpen = !panelOpen)}
        >
          <SlidersIcon class="size-4" />
        </Button>
      </div>
    </div>

    {#if data.catalogErrors.length}
      <Alert.Root variant="destructive" class="m-3 w-auto">
        <Alert.Title>Backend not available</Alert.Title>
        <Alert.Description>{data.catalogErrors.join(" ")}</Alert.Description>
      </Alert.Root>
    {/if}

    <!-- Two panes: specification | output -->
    <div class="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-2">
      <section
        class="flex min-h-[40dvh] flex-col border-b lg:border-r lg:border-b-0"
        aria-label="Specification"
      >
        <div class="flex flex-wrap items-center gap-2 px-3 pt-3 md:px-5">
          <Label for="spec" class="text-sm font-medium">Specification</Label>
          {#if sourceItem}
            <SourceItemBadge
              itemId={sourceItem.id}
              title={sourceItem.title}
              onclear={() => (sourceItem = null)}
            />
          {/if}
          <span class="ml-auto text-xs text-muted-foreground"
            >{specification.length} chars</span
          >
        </div>
        <div class="flex min-h-0 flex-1 flex-col p-3 md:px-5">
          <Textarea
            id="spec"
            bind:value={specification}
            oninput={scheduleAuto}
            placeholder="Describe the software system to design (free text), or load a random example from a dataset."
            class="min-h-64 flex-1 resize-none text-sm leading-relaxed"
          />
          {#if violations.length}
            <ul class="mt-2 grid gap-1 text-xs text-destructive" role="alert">
              {#each violations as v, i (i)}<li>{v.message}</li>{/each}
            </ul>
          {/if}
          <p class="mt-2 text-xs text-muted-foreground">
            {model?.name ?? config.model.model}
            {#if config.prompting.few_shot.enabled}· few-shot k={config
                .prompting.few_shot.k} ({config.prompting.few_shot
                .selection}){/if}
            {#if config.prompting.rag.enabled}· RAG {config.prompting.rag
                .mode}{/if}
            {#if config.prompting.cot.enabled}· CoT{/if}
            {#if config.prompting.gcd}· GCD{/if}
            {#if config.agentic.enabled}· agentic ≤{config.agentic
                .max_iterations}{/if}
          </p>
        </div>
      </section>

      <section class="flex min-h-[60dvh] min-w-0 flex-col" aria-label="Output">
        <div class="flex flex-wrap items-center gap-2 px-3 pt-3 md:px-5">
          <span class="text-sm font-medium">Output</span>
          <Badge variant={gen.error ? "destructive" : "outline"} class="gap-1">
            {#if running}<LoaderIcon class="size-3 animate-spin" />{/if}
            {gen.status}
          </Badge>
          {#if gen.tokenUsage?.total_tokens}
            <span class="text-xs text-muted-foreground">
              {gen.tokenUsage.total_tokens} tokens
              {#if gen.record?.timings?.total_ms}· {(
                  gen.record.timings.total_ms / 1000
                ).toFixed(1)} s{/if}
            </span>
          {/if}
          <div class="ml-auto flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="outline"
              class="gap-1.5"
              disabled={!hasResult || running}
              onclick={openInEvaluate}
            >
              <ScaleIcon class="size-4" /> Open in Evaluate
            </Button>
            {#if sourceItem}
              <!-- Demo flow (M4): the expert diagram goes to the human evaluation, never to the agent. -->
              <Button
                size="sm"
                variant="outline"
                class="gap-1.5"
                disabled={!hasResult || running}
                onclick={openInEvaluate}
                title="Opens Evaluate with the expert diagram of {sourceItem.title} as reference"
              >
                <ScaleIcon class="size-4" /> Evaluate against the expert diagram
              </Button>
            {/if}
            <FeedbackButton
              session={data.session}
              targetType="generation"
              targetId={savedId}
              snapshot={gen.record as Record<string, unknown> | null}
              disabled={running}
            />
            <Button
              size="sm"
              variant="outline"
              class="gap-1.5"
              disabled={!gen.record || running || Boolean(savedId)}
              onclick={requestSave}
            >
              <SaveIcon class="size-4" />
              {savedId ? "Saved" : "Save"}
            </Button>
          </div>
        </div>

        <div class="flex min-h-0 flex-1 flex-col gap-3 p-3 md:px-5">
          {#if gen.error}
            <Alert.Root variant="destructive">
              <Alert.Title>Generation failed</Alert.Title>
              <Alert.Description>{gen.error}</Alert.Description>
            </Alert.Root>
          {/if}
          {#if gen.adjustments.length}
            <div
              class="grid gap-1 rounded-md border bg-muted/40 px-3 py-2 text-xs"
            >
              {#each gen.adjustments as a, i (i)}
                <span>⚙ {a.message}</span>
              {/each}
            </div>
          {/if}

          {#if gen.steps.length || running}
            <div class="grid gap-2">
              <button
                type="button"
                class="flex items-center gap-1 text-left text-xs font-semibold tracking-wider text-muted-foreground uppercase"
                aria-expanded={showSteps}
                onclick={() => (showSteps = !showSteps)}
              >
                <ChevronDownIcon
                  class="size-4 transition-transform {showSteps
                    ? ''
                    : '-rotate-90'}"
                />
                Steps ({gen.steps.length})
              </button>
              {#if showSteps}
                <div class="max-h-[40dvh] overflow-y-auto pr-1">
                  <AgenticOutputView
                    steps={gen.steps}
                    isGenerating={running}
                    outputRule={gen.outputRule}
                    metrics={data.metrics}
                  />
                </div>
              {/if}
            </div>
          {/if}

          <div class="min-h-80 flex-1 overflow-hidden rounded-lg border">
            {#if hasResult}
              <DiagramViewer source={gen.diagram} bind:view={diagramView} />
            {:else}
              <div
                class="flex h-full min-h-80 items-center justify-center p-6 text-center text-sm text-muted-foreground"
              >
                {running
                  ? "Generating…"
                  : "The diagram appears here. Type a specification (auto-generates after a pause) or press Generate."}
              </div>
            {/if}
          </div>
        </div>
      </section>
    </div>
  </div>

  <ConfigPanel bind:open={panelOpen} title="Generation settings">
    <GenerationConfigForm
      bind:config
      caps={data.capabilities}
      datasets={data.datasets}
      metrics={data.metrics}
      {runInfo}
    />
    {#snippet actions()}
      <Button
        variant="ghost"
        size="sm"
        disabled={isDefaultConfig}
        onclick={restoreDefaults}
      >
        <RotateCcwIcon /> Reset all
      </Button>
    {/snippet}
  </ConfigPanel>
</div>

<SaveDialog
  bind:open={saveOpen}
  record={gen.record}
  onsaved={(s) => (savedId = s.id)}
/>
