<script lang="ts">
  import * as Tabs from "$lib/components/ui/tabs/index.js";
  import type { AgenticOutput } from "$lib/data/agenticExample";
  import { exampleAgenticOutput } from "$lib/data/agenticExample";
  import EvaluationPanel from "$lib/features/diagram-generation/components/EvaluationPanel.svelte";
  import GenerationPanel from "$lib/features/diagram-generation/components/GenerationPanel.svelte";
  import ThemeToggle from "$lib/features/diagram-generation/components/ThemeToggle.svelte";
  import { datasetItems } from "$lib/features/diagram-generation/data/dataset-items";

  let datasetItem = $state("");
  let selectedModel = $state("gemma-3-4b");
  let informalSpecification = $state("");
  let referenceDiagram = $state("");
  let fewshot = $state(1);
  let grammarPrompting = $state(true);
  let grammarConstrainedDecoding = $state(true);
  let agentic = $state(false);
  let maxIterations = $state(5);

  let agenticOutput = $state<AgenticOutput | null>(exampleAgenticOutput);

  $effect(() => {
    const item = datasetItems.find((item) => item.value === datasetItem);

    if (!item) return;

    informalSpecification = item.specification;
    referenceDiagram = item.referenceDiagram;
  });
</script>

<div class="mb-4 flex h-screen w-full flex-col gap-6 p-4">
  <Tabs.Root value="generation">
    <div class="mb-2 flex w-full items-center justify-between">
      <Tabs.List>
        <Tabs.Trigger value="generation">Generation</Tabs.Trigger>
        <Tabs.Trigger value="evaluation">Evaluation</Tabs.Trigger>
      </Tabs.List>

      <ThemeToggle />
    </div>

    <Tabs.Content value="generation">
      <GenerationPanel
        bind:datasetItem
        bind:informalSpecification
        bind:referenceDiagram
        bind:selectedModel
        bind:fewshot
        bind:grammarPrompting
        bind:grammarConstrainedDecoding
        bind:agentic
        bind:maxIterations
        {agenticOutput}
      />
    </Tabs.Content>

    <Tabs.Content value="evaluation">
      <EvaluationPanel />
    </Tabs.Content>
  </Tabs.Root>
</div>
