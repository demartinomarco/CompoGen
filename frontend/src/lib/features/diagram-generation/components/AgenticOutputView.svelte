<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import type { AgenticTrace } from "../types";

  import AgenticStepCard from "./AgenticStepCard.svelte";

  let { trace }: { trace: AgenticTrace } = $props();
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Agentic output</Card.Title>
    <Card.Description>
      Thinking, tool calls, tool results, and output in execution order.
    </Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-4">
    {#each trace.steps as step, index}
      <AgenticStepCard {step} {index} />
    {/each}
  </Card.Content>
</Card.Root>
