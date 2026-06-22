<script lang="ts">
  import type { AgenticOutput } from "$lib/data/agenticExample";

  import InputCard from "./InputCard.svelte";
  import OutputCard from "./OutputCard.svelte";
  import SettingsCard from "./SettingsCard.svelte";

  let {
    datasetItem = $bindable(""),
    informalSpecification = $bindable(""),
    referenceDiagram = $bindable(""),
    selectedModel = $bindable("gemma-3-4b"),
    fewshot = $bindable(1),
    grammarPrompting = $bindable(true),
    grammarConstrainedDecoding = $bindable(true),
    agentic = $bindable(false),
    maxIterations = $bindable(5),
    agenticOutput,
  }: {
    datasetItem: string;
    informalSpecification: string;
    referenceDiagram: string;
    selectedModel: string;
    fewshot: number;
    grammarPrompting: boolean;
    grammarConstrainedDecoding: boolean;
    agentic: boolean;
    maxIterations: number;
    agenticOutput: AgenticOutput | null;
  } = $props();
</script>

<div class="grid items-start gap-4 lg:grid-cols-[2fr_1fr]">
  <div class="grid gap-4">
    <InputCard
      bind:datasetItem
      bind:informalSpecification
      bind:referenceDiagram
    />

    <OutputCard
      {agentic}
      {agenticOutput}
      bind:generatedDiagram={referenceDiagram}
    />
  </div>

  <div class="grid gap-4">
    <SettingsCard
      bind:selectedModel
      bind:fewshot
      bind:grammarPrompting
      bind:grammarConstrainedDecoding
      bind:agentic
      bind:maxIterations
    />
  </div>
</div>
