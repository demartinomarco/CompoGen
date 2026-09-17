<script lang="ts">
  /**
   * @component
   * Renders the step-by-step trace of the agentic diagram generation process.
   * Displays each step as a collapsible accordion item, showing the step type
   * and tool name if applicable.
   *
   * @prop {GenerationTrace} trace - The trace object containing the sequence of generation steps.
   * @prop {boolean} [isGenerating=false] - Whether the generation process is currently active.
   * @prop {number} [maxToolIterations=4] - Maximum number of tool calls before stopping the pending skeleton.
   */
  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton";
  import type { GenerationStep, GenerationTrace } from "../types";
  import AgenticStepCard from "./AgenticStepCard.svelte";

  let {
    trace,
    isGenerating = false,
    maxToolIterations = 4,
  }: {
    trace: GenerationTrace;
    isGenerating?: boolean;
    maxToolIterations?: number;
  } = $props();

  let toolCallCount = $derived(
    trace.steps.filter((step) => step.type === "tool_call").length,
  );

  let showPendingStepSkeleton = $derived(
    isGenerating && toolCallCount < maxToolIterations,
  );

  /**
   * Extracts the tool name from a generation step if it is a tool call or result.
   *
   * @param {GenerationStep} step - The generation step to inspect.
   * @returns {string} The name of the tool, or an empty string if the step is not tool-related.
   */
  function getToolName(step: GenerationStep) {
    if (step.type !== "tool_call" && step.type !== "tool_result") return "";
    return step.content.name;
  }
</script>

{#if trace.steps.length > 0}
  <div class="grid min-w-0 gap-2">
    <Accordion.Root type="multiple" class="w-full min-w-0 space-y-2">
      {#each trace.steps as step, index}
        <Accordion.Item
          value="step-{index}"
          class="min-w-0 overflow-hidden rounded-lg border bg-background px-3 md:px-4"
        >
          <Accordion.Trigger class="min-w-0 py-3 hover:no-underline">
            <div
              class="flex min-w-0 flex-1 items-center gap-2 text-sm md:gap-3"
            >
              <span
                class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-muted font-mono text-xs"
              >
                {index + 1}
              </span
              <span class="shrink-0 font-semibold capitalize text-foreground">
                {step.type.replace("_", " ")}
              </span>

              {#if getToolName(step)}
                <span
                  title={getToolName(step)}
                  class="inline-block max-w-[42vw] shrink truncate rounded-md bg-secondary/50 px-2 py-0.5 font-mono text-xs text-secondary-foreground md:max-w-sm"
                >
                  {getToolName(step)}
                </span>
              {/if}
            </div>
          </Accordion.Trigger>

          <Accordion.Content class="pb-4">
            <AgenticStepCard {step} />
          </Accordion.Content>
        </Accordion.Item>
      {/each}
    </Accordion.Root>

    {#if showPendingStepSkeleton}
      <Skeleton class="h-12 w-full" />
    {/if}
  </div>
{:else if showPendingStepSkeleton}
  <div class="grid gap-2">
    <Skeleton class="h-12 w-full" />
  </div>
{:else}
  <p class="text-sm text-muted-foreground">
    No generation steps were recorded.
  </p>
{/if}