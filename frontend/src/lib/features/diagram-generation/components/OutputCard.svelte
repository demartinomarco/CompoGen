<script lang="ts">
  import * as Card from "$lib/components/ui/card/index.js";
  import { Label } from "$lib/components/ui/label";
  import { Textarea } from "$lib/components/ui/textarea";
  import type { AgenticTrace } from "../types";

  import AgenticOutputView from "./AgenticOutputView.svelte";

  let {
    agentic,
    agenticOutput,
    generatedDiagram = $bindable(""),
    isGenerating = false,
    generationError = "",
  }: {
    agentic: boolean;
    agenticOutput: AgenticTrace | null;
    generatedDiagram: string;
    isGenerating?: boolean;
    generationError?: string;
  } = $props();
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Output</Card.Title>
    <Card.Description>Here is the diagram that was generated.</Card.Description>
  </Card.Header>

  <Card.Content class="grid gap-6">
    {#if generationError}
      <div
        class="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
      >
        {generationError}
      </div>
    {/if}

    {#if isGenerating}
      <div
        class="rounded-md border border-dashed p-6 text-sm text-muted-foreground"
      >
        Generating diagram…
      </div>
    {:else}
      <div class="grid gap-3">
        <Label for="generated-diagram">Generated diagram</Label>
        {#if agentic && agenticOutput}
          <AgenticOutputView trace={agenticOutput} />
        {:else}
          <Textarea
            id="generated-diagram"
            bind:value={generatedDiagram}
            class="min-h-32"
            placeholder="The generated diagram will appear here."
          />
        {/if}
      </div>
    {/if}
  </Card.Content>
</Card.Root>
