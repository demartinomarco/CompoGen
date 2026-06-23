<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import type { AgenticOutput } from "../types";

  import AgenticStepCard from "./AgenticStepCard.svelte";

  let { output }: { output: AgenticOutput } = $props();
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Agentic output</Card.Title>
    <Card.Description>
      Thinking, tool calls, tool results, and final output in execution order.
    </Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-4">
    <div class="grid gap-4">
      {#each output.steps as step, index}
        <AgenticStepCard {step} {index} />
      {/each}

      <div class="rounded-lg border bg-card p-4 text-card-foreground shadow-sm">
        <div class="mb-3 flex items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <span class="rounded-md bg-muted px-2 py-1 font-mono text-xs text-muted-foreground">
              Final
            </span>

            <span class="rounded-md border px-2 py-1 text-xs font-medium">
              Final output
            </span>
          </div>

          {#if output.duration !== undefined}
            <span class="font-mono text-xs text-muted-foreground">
              {output.duration}ms
            </span>
          {/if}
        </div>

        <pre class="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{output.finalOutput}</pre>
      </div>
    </div>
  </Card.Content>
</Card.Root>
