<script lang="ts">
  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton";
  import type { MetricsCatalog, TraceStep } from "$lib/api/schema";
  import AgenticStepCard from "./AgenticStepCard.svelte";
  import { outputRuleLabel } from "$lib/generation/stream";

  let {
    steps,
    isGenerating = false,
    outputRule = null,
    metrics = null,
    runId = 0,
  }: {
    steps: TraceStep[];
    isGenerating?: boolean;
    /** The rule that chose the final output (M4). */
    outputRule?: string | null;
    /** Metric catalog (labels / groups of evaluate_diagram results). */
    metrics?: MetricsCatalog | null;
    /** Incremented per generation; resets the accordion state between runs (G10). */
    runId?: number;
  } = $props();

  /** The step being streamed stays open so thinking text is visible as it arrives
   * (G5). G19: the run's auto-opened cards collapse again when the run ends —
   * `autoOpened` records which indices the effect opened so cards the user
   * opened themselves survive the collapse. */
  let open = $state<string[]>([]);
  let autoOpened = $state<number[]>([]);
  let wasGenerating = $state(false);
  /** A new run starts with closed cards and fresh auto-open bookkeeping (G10).
   * Keyed on `runId` actually changing — not on every re-render — so a re-render
   * mid-run (a new step arriving) never wipes the cards opened during it. The
   * sentinel skips the mount run (state is fresh there); `runId` is only read
   * inside the effect, never captured at the top level. */
  let lastRunId: number | null = null;
  $effect(() => {
    if (lastRunId !== null && runId !== lastRunId) {
      open = [];
      autoOpened = [];
    }
    lastRunId = runId;
  });
  $effect(() => {
    const last = steps.length - 1;
    if (
      isGenerating &&
      last > (autoOpened[autoOpened.length - 1] ?? -1) &&
      steps[last]?.type === "thinking"
    ) {
      autoOpened = [...autoOpened, last];
      open = [...open, `step-${last}`];
    }
  });
  /** G19: the run ended — collapse the thinking cards the effect auto-opened
   * (during a long run they all accumulate over the final diagram); cards the
   * user opened manually stay open. */
  $effect(() => {
    const generating = isGenerating;
    if (wasGenerating && !generating) {
      const auto = new Set(autoOpened.map((i) => `step-${i}`));
      open = open.filter((id) => !auto.has(id));
      autoOpened = [];
    }
    wasGenerating = generating;
  });

  function toolName(step: TraceStep) {
    return step.type === "tool_call" || step.type === "tool_result"
      ? step.name
      : "";
  }

  /** G19: the title row previews the output step only — the final answer, not
   * reasoning. A collapsed thinking card must not leak a slice of the raw
   * thought; its trigger shows the number chip and the "thinking" label. */
  function preview(step: TraceStep) {
    if (step.type === "output") {
      return step.content.replace(/\s+/g, " ").slice(0, 90);
    }
    return "";
  }
</script>

{#if steps.length > 0}
  <div class="grid min-w-0 gap-2">
    <Accordion.Root
      type="multiple"
      bind:value={open}
      class="w-full min-w-0 space-y-2"
    >
      {#each steps as step, index (index)}
        <Accordion.Item
          value="step-{index}"
          class="min-w-0 overflow-hidden rounded-lg border bg-background px-3 md:px-4"
        >
          <Accordion.Trigger class="min-w-0 py-2.5 hover:no-underline">
            <div
              class="flex min-w-0 flex-1 items-center gap-2 text-sm md:gap-3"
            >
              <span
                class="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted font-mono text-xs"
              >
                {index + 1}
              </span>
              <span class="shrink-0 font-semibold text-foreground capitalize">
                {step.type.replace("_", " ")}
              </span>
              {#if toolName(step)}
                <span
                  title={toolName(step)}
                  class="inline-block max-w-[42vw] shrink truncate rounded-md bg-secondary/50 px-2 py-0.5 font-mono text-xs text-secondary-foreground md:max-w-sm"
                >
                  {toolName(step)}
                </span>
              {:else if preview(step)}
                <span class="truncate text-xs text-muted-foreground"
                  >{preview(step)}</span
                >
              {/if}
            </div>
          </Accordion.Trigger>
          <Accordion.Content class="pb-4">
            <AgenticStepCard {step} {metrics} />
          </Accordion.Content>
        </Accordion.Item>
      {/each}
    </Accordion.Root>
    {#if isGenerating}
      <Skeleton class="h-10 w-full" />
    {:else if outputRule}
      <p class="text-xs text-muted-foreground" data-testid="output-rule">
        Final diagram: {outputRuleLabel(outputRule)}.
      </p>
    {/if}
  </div>
{:else if isGenerating}
  <div class="grid gap-2">
    <Skeleton class="h-10 w-full" />
  </div>
{/if}
