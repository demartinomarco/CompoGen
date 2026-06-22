<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";
  import type { AgenticOutput } from "$lib/data/agenticExample";

  import AgenticOutputView from "./AgenticOutputView.svelte";

  let {
    agentic,
    agenticOutput,
    generatedDiagram = $bindable(""),
  }: {
    agentic: boolean;
    agenticOutput: AgenticOutput | null;
    generatedDiagram: string;
  } = $props();
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Output</Card.Title>
    <Card.Description>Here is the diagram that was generated.</Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-6">
    <div class="grid gap-3">
      <Label for="generated-diagram">Generated diagram</Label>
      {#if agentic && agenticOutput}
        <AgenticOutputView output={agenticOutput} />
      {:else}
        <Textarea
          id="generated-diagram"
          bind:value={generatedDiagram}
          class="min-h-32"
          placeholder="Describe the structure, entities, relationships, or flow of the reference diagram."
        />
      {/if}
    </div>
  </Card.Content>
</Card.Root>
