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

  /** The step being streamed stays open so thinking text is visible as it arrives. */
  let open = $state<string[]>([]);
  let lastAutoOpened = -1;
  /** A new run starts with closed cards and fresh auto-open bookkeeping (G10). */
  $effect(() => {
    void runId;
    open = [];
    lastAutoOpened = -1;
  });
  $effect(() => {
    const last = steps.length - 1;
    if (
      isGenerating &&
      last > lastAutoOpened &&
      steps[last]?.type === "thinking"
    ) {
      lastAutoOpened = last;
      open = [...open, `step-${last}`];
    }
  });

  function toolName(step: TraceStep) {
    return step.type === "tool_call" || step.type === "tool_result"
      ? step.name
      : "";
  }

  function preview(step: TraceStep) {
    if (step.type === "thinking" || step.type === "output") {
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
