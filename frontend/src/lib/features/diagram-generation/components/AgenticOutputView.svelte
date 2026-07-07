<script lang="ts">
  import * as Accordion from "$lib/components/ui/accordion/index.js";
  import { Skeleton } from "$lib/components/ui/skeleton";
  import type { GenerationTrace } from "../types";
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
</script>

{#if trace.steps.length > 0}
  <div class="grid gap-2">
    <Accordion.Root type="multiple" class="w-full space-y-2">
      {#each trace.steps as step, index}
        <Accordion.Item
          value="step-{index}"
          class="rounded-lg border bg-background px-4"
        >
          <Accordion.Trigger class="py-3 hover:no-underline">
            <div class="flex flex-1 items-center gap-3 text-sm">
              <span
                class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-muted font-mono text-xs"
              >
                {index + 1}
              </span>
              <span class="font-semibold capitalize text-foreground">
                {step.type.replace("_", " ")}
              </span>

              {#if step.type === "tool_call"}
                <span
                  class="rounded-md bg-secondary/50 px-2 py-0.5 font-mono text-xs text-secondary-foreground"
                >
                  {step.content.name}
                </span>
              {/if}

              <time class="ml-auto mr-2 font-mono text-xs text-muted-foreground">
                {new Date(step.timestamp).toLocaleTimeString()}
              </time>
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
  <p class="text-sm text-muted-foreground">No generation steps were recorded.</p>
{/if}
